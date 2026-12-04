import pandas as pd
import re
from pathlib import Path
from datetime import date, datetime, timedelta

import pymorphy3 as pmrph
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial, reduce

from OMA_tools.regions.data_extraction.export_data import *
from OMA_tools.io_data.colors import *

import warnings
warnings.filterwarnings('ignore')


MONTHS_RU = {
    1: 'Январь', 2: 'Февраль', 3: 'Март', 4: 'Апрель',
    5: 'Май', 6: 'Июнь', 7: 'Июль', 8: 'Август',
    9: 'Сентябрь', 10: 'Октябрь', 11: 'Ноябрь', 12: 'Декабрь',
}



class MediascopeInputBuilder:
    """
        Класс для обработки региональных запросов.
    """
    def __init__(
            self, 
            date_filter: list, 
            bca_list: list,
            statistics: list[str],
            regions_id_list: list,
            companies_id_list: list,
            slices: str = ''
        ):
        self.date_filter = date_filter
        self.bca_list = bca_list
        self.statistics = statistics
        self.regions_id_list = regions_id_list
        self.companies_id_list = companies_id_list
        self.slices = slices
        
        self.input_bca_list = []

        self.replacements = {
            'все': 'all',
            'ж': 'w',
            'м': 'm',
        }

        self.standard_slices = [
                    'tvCompanyName',  # телекомпания
                    'regionName',     # регион
        ]

        self.standard_sortings = {'tvCompanyName': 'ASC', 'regionName': 'ASC'}

        # Список допустимых названий каналов
        allowed_statistics = [
            'Share',                            # Share
            'TTVRtgPer',                        # TTV
            'RtgPer',                           # TVR
            'SpotByBreaksStandRtgPerSum',       # Reg.Stand. TVR (20)
            'SpotByBreaksStandSalesRtgPerSum'   # Reg.Stand. Sales TVR (20)
        ]

        print(
            Color.BOLD + Color.RED + "!!!ВНИМАНИЕ!!!" + Color.END + "\n"
            + Color.RED + "Я умею генерировать входные параметры для следующих статистик:" + "\n"
            + "  ∙ Share                                   Share \n"
            + "  ∙ TTVRtgPer                               TTV \n"
            + "  ∙ RtgPer                                  TVR \n"
            + "  ∙ SpotByBreaksStandRtgPerSum              Reg.Stand. TVR (20) \n"
            + "  ∙ SpotByBreaksStandSalesRtgPerSum         Reg.Stand. Sales TVR (20) \n"
            + '\n' + Color.END
        )
        
        # Проверка наличия статистики в списке допустимых
        for statistic in self.statistics:
            if statistic not in allowed_statistics:
                raise ValueError(
                    Color.BOLD + Color.RED + \
                    f"❌ Не умею выгружать данные по статистике '{statistic}'. Выберите статистику из списка: {', '.join(allowed_statistics)}" + \
                    Color.END
                )
    

    def split_by_days(self, start: str, stop: str, split_days: int = 10) -> list:
        """
            Метод для разбивки периода данных по дням.

            Параметры:
            ----------
                start: str
                    Дата старта в формате строки "2026-01-01".
                stop: str
                    Дата окончания в формате строки "2026-01-05".
                split_days: int
                    Количество дней, которое будет содержаться в каждом из периодов. По умолчанию 20 дней.
            
            Returns:
            ----------
                periods: list
                    Список из периодов с разбивкой по дням по 20 дней в каждом.
        """
        start_dt = pd.to_datetime(start)
        stop_dt = pd.to_datetime(stop)

        min_days = split_days // 2   # порог: если последний короче — сливаем

        periods = []
        chunk_start = start_dt

        while chunk_start < stop_dt:
            chunk_end = min(chunk_start + timedelta(days = split_days), stop_dt)
            periods.append([chunk_start, chunk_end])
            chunk_start = chunk_end + timedelta(days = 1)

        # Если последний период короче порога и есть предыдущий — сливаем
        if len(periods) >= 2:
            last_start, last_end = periods[-1]
            if (last_end - last_start).days < min_days:
                prev_start, _ = periods[-2]
                periods[-2] = [prev_start, last_end]
                periods.pop()

        # Форматируем
        periods = [
            [(s.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d"))]
            for s, e in periods
        ]
        return periods
    

    def split_by_months(self, start: str, stop: str) -> list:
        """
            Метод для разбиения периода данных по месяцам.

            Параметры:
            ----------
                start: str
                    Дата старта в формате строки "2026-01-01".
                stop: str
                    Дата окончания в формате строки "2026-01-05".
            
            Returns:
            ----------
                periods: list
                    Список из периодов с разбивкой по месяцам.
        """
        periods = []

        start_date = pd.to_datetime(start).date()
        stop_date = pd.to_datetime(stop).date()

        chunk_start = start_date

        while chunk_start <= stop_date:
            # первый день следующего месяца
            if chunk_start.month == 12:
                next_month = date(chunk_start.year + 1, 1, 1)
            else:
                next_month = date(chunk_start.year, chunk_start.month + 1, 1)

            chunk_end = min(next_month - timedelta(days=1), stop_date)

            periods.append([(
                chunk_start.strftime("%Y-%m-%d"),
                chunk_end.strftime("%Y-%m-%d"),
            )])

            chunk_start = next_month
        return periods



    def split_date_filter_by_periods(self):
        """
            Метод для формирования периодов для выгрузки данных. 
            Если требуется выгрузить данные по дням, то указанный период разбивается таким образом на периоды, что в каждом оказывается по 20 дней.
            Если требуется выгрузить данные по месяцам, то указанный период разбивается на месяцы.
        """
        periods = []

        start_date = pd.to_datetime(self.date_filter[0][0])
        stop_date = pd.to_datetime(self.date_filter[0][1])

        if start_date > stop_date:
            raise ValueError(
                Color.BOLD + Color.RED + \
                f"Дата старта {self.date_filter[0][0]} не может быть позже даты конца {self.date_filter[0][1]}." + \
                Color.END
            )
        
        if self.slices == 'по дням':
            print(
                Color.BOLD + Color.INDIGO + \
                f"Разбиваю заданный временной отрезок {(self.date_filter[0][0], self.date_filter[0][1])} на N периодов, в каждом из которых по 20 дней." + "\n" + \
                Color.END
            )
            periods = self.split_by_days(self.date_filter[0][0], self.date_filter[0][1])
        
        elif self.slices == 'по месяцам':
            print(
                Color.BOLD + Color.INDIGO + \
                f"Разбиваю заданный временной отрезок {(self.date_filter[0][0], self.date_filter[0][1])} по месяцам." + "\n" + \
                Color.END
            )
            periods = self.split_by_months(self.date_filter[0][0], self.date_filter[0][1])
        
        else:
            if stop_date > start_date + pd.DateOffset(years = 1):
                raise ValueError('Не могу выгружать данные больше, чем за 1 год. Выберите другой период для выгрузки!')

            print(
                Color.BOLD + Color.INDIGO + \
                f"Дополнительную разбивку не делаю. Выгрузка будет воспроизводиться для всего периода целиком." + "\n" + \
                Color.END
            )
            periods = [self.date_filter]
        
        print(Color.BOLD + Color.GREEN + f"=== СДЕЛАЛ РАЗБИВКУ {self.date_filter} НА {len(periods)} шт. ПЕРИОДОВ. ===\n" + Color.END)
        
        return periods
    

    @staticmethod
    def detect_lang(text: str):
        """
            Вспомогательный метод для определения, на какой языке написан текст: на русском или на английском.
        """
        cyrillic = len(re.findall(r'[а-яА-ЯёЁ]', text))
        latin = len(re.findall(r'[a-zA-Z]', text))
        
        if cyrillic == 0 and latin == 0:
            return 'unknown'   # только цифры/символы
        if cyrillic >= latin:
            return 'ru'
        return 'en'
    
    
    def translate_key(self, key):
        # заменяем целые слова/токены, чтобы 'w' не задел букву внутри слова
        return re.sub(r'\b(все|ж|м)\b', lambda m: self.replacements[m.group(0)], key)
    

    def make_bca_list(self):
        """
            Метод для формирования списка из ЦА в формате mediascope_api.
        """
        # ШАГ 1. Приведение к нижнему регистру списка из ЦА.
        bca_list_lowered = [bca.lower() for bca in self.bca_list]

        # ШАГ 2. Проверяем, все ли аудитории записаны по-русски. Если нет, то делаем конвертацию в русский язык.
        lang_dict = {bca_lowered: MediascopeInputBuilder.detect_lang(bca_lowered) for bca_lowered in bca_list_lowered}
        if all(v == 'en' for v in lang_dict.values()):
            print("Все тексты на английском.")
            self.input_bca_list = bca_list_lowered
            return self.input_bca_list
        
        else:
            print(Color.RED + "❌ Не все тексты на английском. Делаю конвертацию." + "\n" +Color.END)
            lang_dict = {self.translate_key(k): v for k, v in lang_dict.items()}
            self.input_bca_list = list( lang_dict.keys() )
            return self.input_bca_list
    

    def make_basedemo_filter_dict(self):
        """
            Метод для формирования словаря из ЦА в формате mediascope_api.
            Ключ - название ЦА на русском, значение - запись ЦА в формате mediascope_api.
        """
        SEX_MAP = {
            'm': 1, 'м': 1,
            'w': 2, 'ж': 2,
        }
        
        basedemo_filter_dict = {}

        for bca in self.input_bca_list:
            label = bca.split()[0].lower() if bca.split() else ''
            sex = SEX_MAP.get(label)
            sex_clause = f' AND sex = {sex}' if sex else ''

            if '+' in bca:
                m = re.search(r'\d+', bca)
                if not m:
                    continue
                number = int(m.group())
                basedemo_filter = f'age >= {number}{sex_clause}'

            elif re.search(r'\d+\s*-\s*\d+', bca):
                nums = [int(n) for n in re.findall(r'\d+', bca)]
                low, high = nums[0], nums[1]
                basedemo_filter = f'age >= {low} AND age <= {high}{sex_clause}'

            else:
                continue

            basedemo_filter_dict[bca] = basedemo_filter
        
        return basedemo_filter_dict
    

    def generate_input_params(self):
        """
            Метод для генерации входных параметров для выгрузки
        """
        # ШАГ 1. Определение выгружаемых периодов
        periods = self.split_date_filter_by_periods()

        # ШАГ 2. Определение выгружаемых ЦА
        self.input_bca_list = self.make_bca_list()

        # ШАГ 3. Генерация списка из ЦА в формате mediascope_api (генерация basedemo_filter)
        basedemo_filter_dict = self.make_basedemo_filter_dict()

        # ШАГ 4. В зависимости от выгружаемой статистики определяем настройки подключения к БД
        options ={}
        if any(k in self.statistics for k in ['Share', 'TTVRtgPer', 'RtgPer']):
            options = {
                "kitId": 3,
                "totalType": "TotalChannels"
            }
        
        elif any(k in self.statistics for k in ['SpotByBreaksStandRtgPerSum', 'SpotByBreaksStandSalesRtgPerSum']):
            options = {
                "kitId": 3,                   # TV Index Cities,
                "standRtg" : {
                    "useRealDuration" : True,   # расчет по реальной длительности ролика.
                    "standardDuration" : 20     # стандартная длительность 20 сек.
                },
                "issueType": "AD"             # Тип события - Ролики
            }
        

        # ШАГ 5. Генерация словаря выгружаемых регионов на основании списка из ЦА
        regions_dict = dict( zip(self.input_bca_list, [self.regions_id_list] * len(self.input_bca_list)) )

        # ШАГ 6. Генерация словаря выгружаемых телекомпаний на основании списка из ЦА
        companies_dict = dict( zip(self.input_bca_list, self.companies_id_list * len(self.input_bca_list)) )

        # ШАГ 7. Генерация разбиения
        slices = []

        slices_lowered = (self.slices or '').strip().lower()

        if slices_lowered == 'по дням':
            slices = self.standard_slices + ['researchDate']
            self.standard_sortings['researchDate'] = 'ASC'

        elif slices_lowered == 'по месяцам':
            slices = self.standard_slices + ['researchMonth']
            self.standard_sortings['researchMonth'] = 'ASC'
        
        elif slices_lowered == '':
            slices = self.standard_slices

        else:
            raise ValueError(f"Неизвестный вариант slices: {self.slices}")


        # ШАГ 8. Агрегация всех входных параметров в словарь 
        input_params = {
            'periods': periods,                     # список из выгружаемых временных периодов.
            'bca': self.input_bca_list,             # список из ЦА.
            'basedemo': basedemo_filter_dict,       # словарь из ЦА, заданных в формате mediascope_api.
            'regions': regions_dict,                # словарь из выгружаемых ID регионов.
            'companies': companies_dict,            # словарь из выгружаемых ID телекомпаний
            'statistics': self.statistics,          # выгружаемые статистики.
            'slices': slices,                       # Разбивки
            'sortings': self.standard_sortings,     # Сортировки
            'options': options,                     # параметры для БД.
        }

        print(Color.BOLD + Color.DARK_BLUE + f"⭐ ВСЕ ВХОДНЫЕ ПАРАМЕТРЫ ДЛЯ РАСЧЕТА СФОРМИРОВАНЫ!" + Color.END)
        return input_params
    

    def generate_tasks_json_full(self, input_params: dict):
        """
            Метод для генерации задач в формате JSON для отправки на сервер.

            Параметры:
            ----------
                input_params: dict
                    Входные параметры для формирования задач в формате JSON.
            
            Returns:
            ----------
                json_tasks_by_periods: dict
                    Фулл-словарь с задачами в формате JSON.
                input_periods: dict
                    Словарь с периодами выгрузок. 
                    Если выгрузка по месяцам, то в качестве ключа выступает название месяца и года, например, "Январь 2025".
                    В противном случае ключ - индекс периода

        """
        input_periods = {}
        if self.slices == 'по месяцам':
            for period in input_params['periods']:
                target_date = pd.to_datetime(period[0][0])
                target_date_str = f"{MONTHS_RU[target_date.month]} {target_date.year}"
                input_periods[target_date_str] = period

        else:
            for i, period in enumerate(input_params['periods']):
                input_periods[i] = period
                    

        if {'SpotByBreaksStandRtgPerSum', 'SpotByBreaksStandSalesRtgPerSum'} & set(self.statistics):
            print(Color.BOLD + Color.BROWN + '\n=== ГЕНЕРИРУЮ ЗАДАЧИ ДЛЯ РАСЧЕТА ТИПА CROSSTAB === \n' + Color.END)
            json_tasks_by_periods = {}

            # Для каждого периода создаем набор задач
            for i, period in input_periods.items():
                task = Builder().generate_crosstab_json_tasks(
                    date_filter = period, 
                    bca_list = input_params['bca'], 
                    company_dict = input_params['companies'], 
                    regions_dict = input_params['regions'], 
                    basedemo_dict = input_params['basedemo'],
                    statistics = input_params['statistics'], 
                    slices = input_params['slices'], 
                    sortings = input_params['sortings'],
                    break_filter = 'breaksDistributionType IN (L)',   # Фильтр блоков: Блок распространение - локальный
                    options = input_params['options']
                )
                json_tasks_by_periods[i] = task
                print('\n')
            return json_tasks_by_periods, input_periods
        
        elif {'Share', 'TTVRtgPer', 'RtgPer'} & set(self.statistics):
            print(Color.BOLD + Color.BROWN + '\n=== ГЕНЕРИРУЮ ЗАДАЧИ ДЛЯ РАСЧЕТА ТИПА TIMEBAND === \n' + Color.END)
            json_tasks_by_periods = {}
            # Для каждого периода создаем набор задач
            for i, period in input_periods.items():
                task = Builder().generate_json_tasks(
                    date_filter = period, 
                    bca_list = input_params['bca'], 
                    company_dict = input_params['companies'], 
                    regions_dict = input_params['regions'], 
                    basedemo_dict = input_params['basedemo'],
                    statistics = input_params['statistics'], 
                    slices = input_params['slices'], 
                    sortings = input_params['sortings']
                )
                json_tasks_by_periods[i] = task
                print('\n')
            return json_tasks_by_periods, input_periods
        


class RegionsRequests:
    """
        Класс для обработки Региональных запросов.
    """
    def __init__(self, periods: list, json_tasks_by_periods: dict, statistic: str, slices: str = ''):
        self.periods = periods
        self.json_tasks_by_periods = json_tasks_by_periods
        self.statistic = statistic
        self.slices = slices

        #if len(self.statistics) > 1:
        #    raise ValueError(f"Задано больше 1 статистики для выгрузки. Пожалуйста, задайте только 1.")

        if self.slices is not None:
            self.slices = self.slices.lower()
        
        # Переименование статистик
        self.stat_rename = {
            'SpotByBreaksStandRtgPerSum': 'Reg.Stand. TVR (20)',
            'SpotByBreaksStandSalesRtgPerSum': 'Reg.Stand. Sales TVR (20)',
            'RtgPer': 'TVR',
            'TTVRtgPer': 'TTV'
        }

        # ШАГ 2. Создание названия выходного файла с выгрузкой
        from datetime import date
        self.today = date.today()
    

    

    def _select_reference_channels(self, data: pd.DataFrame, reference_names: set, period_column: str):
        """
            Внутренний метод для отбора только нужных каналов-городов.

            Параметры:
            ----------
                data: pd.DataFrame
                    Таблица со свежевыгруженными данными для фильтрации нужных каналов-городов.
                reference_names: set
                    Сет из референсных каналов-городов, которые нужно отобрать из общей массы.
                period_column: str
                    Название колонки с периодом (Date, Month)

            Returns:
            ----------
        """
        found_parts = []

        metric_col = self.statistic  # колонка со статистикой
        for period in data[period_column].dropna().unique():
            df = data[data[period_column] == period]

            res_per_date = []
            for bca in df['ЦА'].dropna().unique():
                table = df[df['ЦА'] == bca]

                # Имена, которые есть, но с нулевыми/пустыми значениями
                zero_names = set(
                    table.loc[
                        table['tvCompanyName'].isin(reference_names)
                        & (table[metric_col].isna() | (table[metric_col] == 0)),
                        'tvCompanyName'
                    ].dropna()
                )
                if zero_names:
                    print(
                        '\n' + Color.BOLD + Color.ORANGE + \
                        f"'{period}' | '{bca}' — нулевые значения: " + Color.END + \
                        f"{sorted(zero_names)}" + '\n'
                    )
            
                found = table[table['tvCompanyName'].isin(reference_names)]
                if not found.empty:
                    res_per_date.append(found)

            if res_per_date:
                found_parts.append(pd.concat(res_per_date, ignore_index = True))

        if found_parts:
            period_df = pd.concat(found_parts, ignore_index = True)
            period_df[period_column] = pd.to_datetime(period_df[period_column])
            final_period_df = (
                period_df.sort_values(period_column)
                        .reset_index(drop = True)
            )
            final_period_df[period_column] = final_period_df[period_column].dt.strftime('%Y-%m-%d')
        else:
            final_period_df = pd.DataFrame()
        
        return final_period_df


    def daily_export(
            self, 
            executor_task, 
            reference_table: pd.DataFrame, 
            out_path: str = None, 
            save_to_file: bool = True
        ) -> dict:
        """
            Метод для выгрузки данных для запроса в разбивке по дням.

            Параметры:
            ----------
                executor_task: func
                    Функция для расчета задачи.
                        - Если TimeBand, то executor_task = Builder().execute_timeband_task
                        - Если CrossTab, то executor_task = Builder().execute_crosstab_task 
                reference_table: pd.DataFrame
                    Таблица из референсных каналов-городов, которые нужно отобрать из общей массы.
                out_path: str
                    Путь к папке, куда будут сохраняться выгрузки.
            
            Returns:
            ----------
                final_dict: словарь с выгрузкой для всех запрашиваемых ЦА в разбивке по дням.
                    Ключ - название ЦА
                    Значение - Датафрейм по каналам-городам для конкретной ЦА в разбивке по дням.
        """
        # ШАГ 1. Создание названия выходного файла с выгрузкой, основываясь на сегодняшней дате.
        if save_to_file:
            filename = f"Выгрузка по дням {self.stat_rename.get(self.statistic, self.statistic)} ({self.today:%Y-%m-%d})"
            output_filepath = out_path + filename + '.xlsx'

        # ШАГ 2. Выгрузка данных
        import time

        reference_names = set(reference_table['tvCompanyName'])

        # Функция расчёта
        #executor_task = Builder().execute_crosstab_task 

        results = {}
        for period, json_tasks in self.json_tasks_by_periods.items():
            start = time.perf_counter()

            # ШАГ 1. Задаём период для выгрузки данных
            date_filter = self.periods[period]
            exp_serv = ExportService(date_filter)

            export_func = exp_serv.export_by_days
    
            export = partial(
                exp_serv.export_one,
                export_func = export_func,
                statistics = [self.statistic],
                executor = executor_task,
            )

            period_results = {}

            with ThreadPoolExecutor(max_workers = 8) as executor:
                futures = {
                    executor.submit(export, bca, task_json): bca
                    for bca, task_json in json_tasks.items()
                }
                for future in as_completed(futures):
                    bca, df = future.result()
                    period_results[bca] = df
            
            end = time.perf_counter()
            print(Color.BLUE + f'✅ 🏁 Время расчета задач по факту вышло: {((end - start) / 60.):0.2f} мин.' + Color.END)

            # ШАГ 4. Итоговый датафрейм с выгрузкой для одного периода
            res_df = pd.concat(period_results.values(), ignore_index = True)

            # ШАГ 5. Проверка наличия колонки перед to_numeric
            if self.statistic in res_df.columns:
                res_df[self.statistic] = pd.to_numeric(
                    res_df[self.statistic], errors = 'coerce'
                )
                num_cols = res_df.select_dtypes(include = 'number').columns
                res_df[num_cols] = res_df[num_cols].fillna(0)
            
            # ШАГ 4. Переименование локальных каналов. Нужно для того, чтобы совместить с референсной таблицей каналов-городов.
            values = ['ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)', 'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)']
            mapping = {
                'ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ 78 САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
                'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
            }

            present = res_df.loc[
                res_df['tvCompanyName'].isin(values), 'tvCompanyName'
            ].unique()

            if len(present) == len(values):
                print(f"Делаю замену для обоих каналов: {list(present)}")
            elif present.size:
                print(f"Найден только: {list(present)}")
            else:
                print("Ни одного из значений нет — замена не нужна")

            if present.size:
                res_df['tvCompanyName'] = res_df['tvCompanyName'].replace(mapping)

            # ШАГ 6. Оставляем только прогнозируемые каналы-города. Для каждого дня и ЦА отбираем только нужные каналы-города
            final_period_df = self._select_reference_channels(res_df, reference_names, 'Date')

            results[period] = final_period_df.reset_index(drop = True)

        # ШАГ 7. Формирование итоговой таблицы с выгрузкой по всем периодам
        exported_df = pd.concat(results.values(), ignore_index = True)

        from IPython.display import display
        display(exported_df.head())
        
        exported_df.rename(
            columns = {'tvCompanyName': 'Канал', 'regionName': 'Регион'},
            inplace = True
        )

        #from IPython.display import display
        #display(exported_df.head())

        # ШАГ 8. Форматирование итоговой таблицы
        value_col = self.statistic
        final_dict = {}

        for bca, grp in exported_df.groupby('ЦА'):
            pivoted = grp.pivot(
                index = 'Date', columns = 'Канал', values = value_col
            )

            pivoted_sorted = (
                pivoted
                .reset_index()
                .assign(Date = lambda d: pd.to_datetime(d['Date'], errors = 'coerce'))
                .dropna(subset = ['Date'])
                .sort_values('Date')
                .assign(Date = lambda d: d['Date'].dt.strftime('%Y-%m-%d'))
                .rename(columns = {'Date': 'Дата'})
            )

            # NaN -> 0 (по умолчанию включено; убери, если NaN значащие)
            num_cols = pivoted_sorted.select_dtypes(include = 'number').columns
            pivoted_sorted[num_cols] = pivoted_sorted[num_cols].fillna(0)

            final_dict[bca] = pivoted_sorted.reset_index(drop = True)

        # ШАГ 9. Сохранение в выходной файл выгруженных данных
        if save_to_file:
            Builder().save_tables_to_excel(final_dict, output_filepath, 'Дата')
        return final_dict
        

    def monthly_export(
            self, 
            executor_task, 
            reference_table: pd.DataFrame,
            out_path: str = None, 
            save_to_file: bool = True) -> pd.DataFrame:
        """
            Метод для выгрузки данных для запроса в разбивке по месяцам.

            Параметры:
            ----------
                executor_task: func
                    Функция для расчета задачи.
                        - Если TimeBand, то executor_task = Builder().execute_timeband_task
                        - Если CrossTab, то executor_task = Builder().execute_crosstab_task 
                reference_table: pd.DataFrame
                    Таблица из референсных каналов-городов, которые нужно отобрать из общей массы.
                out_path: str
                    Путь к папке, куда будут сохраняться выгрузки.
            
            Returns:
            ----------
                final_dict: словарь с выгрузкой для всех запрашиваемых ЦА в разбивке по дням.
                    Ключ - название ЦА
                    Значение - Датафрейм по каналам-городам для конкретной ЦА в разбивке по дням.
        """
        # ШАГ 1. Создание названия выходного файла с выгрузкой, основываясь на сегодняшней дате.
        if save_to_file:
            filename = f"Выгрузка {self.stat_rename.get(self.statistic, self.statistic)} ({self.today:%Y-%m-%d})"
            output_filepath = out_path + filename + '.xlsx'

        # ШАГ 2. Выгрузка данных
        import time

        reference_names = set(reference_table['tvCompanyName'])

        results = {}
        for period, json_tasks in self.json_tasks_by_periods.items():
            start = time.perf_counter()

            # ШАГ 3. Задаём период для выгрузки данных
            date_filter = self.periods[period]
            exp_serv = ExportService(date_filter)

            export_func = (
                exp_serv.export_by_days if self.slices == 'по дням'
                else exp_serv.export_period
            )
            export = partial(
                exp_serv.export_one,
                export_func = export_func,
                statistics = [self.statistic],
                executor = executor_task,
            )

            period_results = {}

            with ThreadPoolExecutor(max_workers = 8) as executor:
                futures = {
                    executor.submit(export, bca, task_json): bca
                    for bca, task_json in json_tasks.items()
                }
                for future in as_completed(futures):
                    bca, df = future.result()
                    period_results[bca] = df
            
            end = time.perf_counter()
            print(Color.BLUE + f'✅ 🏁 Время расчета задач по факту вышло: {((end - start) / 60.):0.2f} мин.' + Color.END)

            # ШАГ 4. Итоговый датафрейм с выгрузкой для одного периода
            res_df = pd.concat(period_results.values(), ignore_index = True)

            # ШАГ 5. Проверка наличия колонки перед to_numeric
            if self.statistic in res_df.columns:
                res_df[self.statistic] = pd.to_numeric(
                    res_df[self.statistic], errors = 'coerce'
                )
                num_cols = res_df.select_dtypes(include = 'number').columns
                res_df[num_cols] = res_df[num_cols].fillna(0)
            
            # ШАГ 4. Переименование локальных каналов. Нужно для того, чтобы совместить с референсной таблицей каналов-городов.
            values = ['ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)', 'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)']
            mapping = {
                'ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ 78 САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
                'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
            }

            present = res_df.loc[
                res_df['tvCompanyName'].isin(values), 'tvCompanyName'
            ].unique()

            if len(present) == len(values):
                print(f"Делаю замену для обоих каналов: {list(present)}")
            elif present.size:
                print(f"Найден только: {list(present)}")
            else:
                print("Ни одного из значений нет — замена не нужна")

            if present.size:
                res_df['tvCompanyName'] = res_df['tvCompanyName'].replace(mapping)

            #from IPython.display import display
            #display(res_df.head())

            # ШАГ 6. Оставляем только прогнозируемые каналы-города
            found_parts = []

            for bca in res_df['ЦА'].unique():
                table = res_df[res_df['ЦА'] == bca]
                found_parts.append(table[table['tvCompanyName'].isin(reference_names)])

                missing = reference_names - set(table['tvCompanyName'])
                if missing:
                    print(f"Для '{bca}' нет в reference: {sorted(missing)}")
            
            final_period_df = pd.concat(found_parts).reset_index(drop = True)

            # ШАГ 7. Переименование колонки статистики
            column_name = period
            # Переименовываем колонку со статистикой в названием периода (например, "Январь 2025") и перемещаем ее в самый конец
            final_period_df = (
                final_period_df
                .rename(columns = {self.statistic: column_name})
                .pipe(lambda d: d[[c for c in d.columns if c != column_name] + [column_name]])
            )

            results[period] = final_period_df.reset_index(drop = True)
        
        # ШАГ 8. Формирование итоговой таблицы с выгрузкой по месяцам
        keys = ['tvCompanyName', 'regionName', 'ЦА']
        exported_df = reduce(
            lambda left, right: pd.merge(left, right, on = keys, how = 'inner'),
            results.values(),
        )
        exported_df = exported_df.rename(
            columns = {'tvCompanyName': 'Канал', 'regionName': 'Регион'}
        )

        # ШАГ 9. Задаем ширину колонок в выходном файле
        if save_to_file:
            column_configs = []
            for col in exported_df.columns:
                series = exported_df[col]

                if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
                    column_configs.append({'header': col, 'width': 16.0, 'format': 'number'})
                else:
                    # текстовые — задаём ширину по имени, иначе дефолт
                    width = {'Канал': 30.0, 'Регион': 20.0, 'ЦА': 12.0}.get(col, 18.0)
                    column_configs.append({'header': col, 'width': width, 'format': 'text'})

            # ШАГ 10. Проверка, что указанная папка, в которую собираемся сохранять данные, существует.
            out_path = Path(output_filepath)
            out_path.parent.mkdir(parents = True, exist_ok = True)

            # ШАГ 11. Сохранение даных в выходной файл
            try:
                with pd.ExcelWriter(out_path, engine = 'xlsxwriter') as writer:
                    Builder().make_style_of_table(
                        writer = writer,
                        df = exported_df,
                        sheet_name = 'Итог',
                        column_configs = column_configs,
                        date_columns = [],      # ← дат нет, чтобы «Дата» случайно не подхватилась
                    )

            except Exception as e:
                print(f"❌ Не удалось сохранить файл {out_path}: {e}")
                raise
            else:
                print('\n' + f"✅ Файл сохранён: {out_path}")

        return exported_df.reset_index(drop = True)
    


    def period_export(
            self, 
            executor_task, 
            reference_table: pd.DataFrame, 
            out_path: str = None, 
            save_to_file: bool = True
        ) -> pd.DataFrame:
        """
            Метод для выгрузки данных для запроса за указанный период.

            Параметры:
            ----------
                executor_task: func
                    Функция для расчета задачи.
                        - Если TimeBand, то executor_task = Builder().execute_timeband_task
                        - Если CrossTab, то executor_task = Builder().execute_crosstab_task 
                reference_table: pd.DataFrame
                    Таблица из референсных каналов-городов, которые нужно отобрать из общей массы.
                out_path: str
                    Путь к папке, куда будут сохраняться выгрузки.
            
            Returns:
            ----------
                final_dict: словарь с выгрузкой для всех запрашиваемых ЦА в разбивке по дням.
                    Ключ - название ЦА
                    Значение - Датафрейм по каналам-городам для конкретной ЦА в разбивке по дням.
        """
        # ШАГ 1. Создание названия выходного файла с выгрузкой, основываясь на сегодняшней дате.
        if save_to_file:
            filename = f"Выгрузка {self.stat_rename.get(self.statistic, self.statistic)} ({self.today:%Y-%m-%d})"
            output_filepath = out_path + filename + '.xlsx'

        # ШАГ 2. Выгрузка данных
        import time

        reference_names = set(reference_table['tvCompanyName'])

        results = {}
        for period, json_tasks in self.json_tasks_by_periods.items():
            start = time.perf_counter()

            # ШАГ 3. Задаём период для выгрузки данных
            date_filter = self.periods[period]
            exp_serv = ExportService(date_filter)

            export_func = (
                exp_serv.export_by_days if self.slices == 'по дням'
                else exp_serv.export_period
            )
            export = partial(
                exp_serv.export_one,
                export_func = export_func,
                statistics = [self.statistic],
                executor = executor_task,
            )

            period_results = {}

            with ThreadPoolExecutor(max_workers = 8) as executor:
                futures = {
                    executor.submit(export, bca, task_json): bca
                    for bca, task_json in json_tasks.items()
                }
                for future in as_completed(futures):
                    bca, df = future.result()
                    period_results[bca] = df
            
            end = time.perf_counter()
            print(Color.BLUE + f'✅ 🏁 Время расчета задач по факту вышло: {((end - start) / 60.):0.2f} мин.' + Color.END)

            # ШАГ 4. Итоговый датафрейм с выгрузкой для одного периода
            res_df = pd.concat(period_results.values(), ignore_index = True)

            # ШАГ 5. Проверка наличия колонки перед to_numeric
            if self.statistic in res_df.columns:
                res_df[self.statistic] = pd.to_numeric(
                    res_df[self.statistic], errors = 'coerce'
                )
                num_cols = res_df.select_dtypes(include = 'number').columns
                res_df[num_cols] = res_df[num_cols].fillna(0)
            
            # ШАГ 4. Переименование локальных каналов. Нужно для того, чтобы совместить с референсной таблицей каналов-городов.
            values = ['ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)', 'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)']
            mapping = {
                'ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ 78 САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
                'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
            }

            present = res_df.loc[
                res_df['tvCompanyName'].isin(values), 'tvCompanyName'
            ].unique()

            if len(present) == len(values):
                print(f"Делаю замену для обоих каналов: {list(present)}")
            elif present.size:
                print(f"Найден только: {list(present)}")
            else:
                print("Ни одного из значений нет — замена не нужна")

            if present.size:
                res_df['tvCompanyName'] = res_df['tvCompanyName'].replace(mapping)

            #from IPython.display import display
            #display(res_df.head())

            # ШАГ 6. Оставляем только прогнозируемые каналы-города
            found_parts = []

            for bca in res_df['ЦА'].unique():
                table = res_df[res_df['ЦА'] == bca]
                found_parts.append(table[table['tvCompanyName'].isin(reference_names)])

                missing = reference_names - set(table['tvCompanyName'])
                if missing:
                    print(f"Для '{bca}' нет в reference: {sorted(missing)}")
            
            final_period_df = pd.concat(found_parts).reset_index(drop = True)

            # Переименовываем колонку со статистикой
            col = self.stat_rename.get(self.statistic, self.statistic)

            # Переименовываем колонку со статистикой и перемещаем ее в самый конец
            final_period_df = (
                final_period_df
                .rename(columns = {self.statistic: col})
                .pipe(lambda d: d[[c for c in d.columns if c != col] + [col]])
            )

            results[period] = final_period_df.reset_index(drop = True)

        # ШАГ 7. Формируем итоговый датафрейм с выгрузкой за период.
        exported_df = pd.concat(results.values(), ignore_index = True)
        exported_df = exported_df.rename(
            columns = {'tvCompanyName': 'Канал', 'regionName': 'Регион'}
        )

        # ШАГ 8. Задаем ширину колонок в выходном файле
        if save_to_file:
            column_configs = []
            for col in exported_df.columns:
                series = exported_df[col]

                if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
                    column_configs.append({'header': col, 'width': 16.0, 'format': 'number'})
                else:
                    # текстовые — задаём ширину по имени, иначе дефолт
                    width = {'Канал': 30.0, 'Регион': 20.0, 'ЦА': 12.0}.get(col, 18.0)
                    column_configs.append({'header': col, 'width': width, 'format': 'text'})

            # ШАГ 9. Проверка, что указанная папка, в которую собираемся сохранять данные, существует.
            out_path = Path(output_filepath)
            out_path.parent.mkdir(parents = True, exist_ok = True)

            # ШАГ 10. Сохранение даных в выходной файл
            try:
                with pd.ExcelWriter(out_path, engine = 'xlsxwriter') as writer:
                    Builder().make_style_of_table(
                        writer = writer,
                        df = exported_df,
                        sheet_name = 'Итог',
                        column_configs = column_configs,
                        date_columns = [],      # ← дат нет, чтобы «Дата» случайно не подхватилась
                    )

            except Exception as e:
                print(f"❌ Не удалось сохранить файл {out_path}: {e}")
                raise
            else:
                print('\n' + f"✅ Файл сохранён: {out_path}")

        return exported_df.reset_index(drop = True)
    

    def export_pipeline(self, reference_table: pd.DataFrame, out_path: str = None, save_to_file: bool = True):
        """
            Пайплайн для выгрузки данных.

            Параметры:
            ----------
                reference_table: pd.DataFrame
                    Таблица из референсных каналов-городов, которые нужно отобрать из общей массы.
                out_path: str
                    Путь к папке, куда будут сохраняться выгрузки.
        """
        executor_task = None

        # ШАГ 1. Определение функции для выгрузки (Отчет TimeBand или CrossTab)
        if self.statistic in ['SpotByBreaksStandRtgPerSum', 'SpotByBreaksStandSalesRtgPerSum']:
            print(f"Статистику {self.statistic} выгружаю через задачу типа CrossTab." + '\n')
            executor_task = Builder().execute_crosstab_task
        
        else:
            print(f"Статистику {self.statistic} выгружаю через задачу типа TimeBand." + '\n')

        # ШАГ 2. Определение булевой переменной и выгрузка данных
        if self.slices == 'по дням':
            output_dict = self.daily_export(executor_task, reference_table, out_path = out_path, save_to_file = save_to_file)
            return output_dict
        
        elif self.slices == 'по месяцам':
            output_df = self.monthly_export(executor_task, reference_table, out_path = out_path, save_to_file = save_to_file)
            return output_df
        
        elif self.slices == '':
            output_df = self.period_export(executor_task, reference_table, out_path = out_path, save_to_file = save_to_file)
            return output_df
            


    def export_GRP(self, reference_table: pd.DataFrame, out_path: str):
        """
            Метод для выгрузки данных по GRP с использованием задач типа CrossTab.
        """
        # ШАГ 1. Определение булевой переменной
        by_days = False
        if self.slices == 'по дням':
            by_days = True

        # ШАГ 2. Создание названия выходного файла с выгрузкой
        from datetime import date
        today = date.today()

        if by_days:
            filename = f"Выгрузка по дням {self.stat_rename.get(self.statistic, self.statistic)} ({today:%Y-%m-%d})"
        else:
            filename = f"Выгрузка {self.stat_rename.get(self.statistic, self.statistic)} ({today:%Y-%m-%d})"
        output_filepath = out_path + filename + '.xlsx'

        # ШАГ 3. Выгрузка данных
        import time

        reference_names = set(reference_table['tvCompanyName'])
        # Функция расчёта
        executor_task = Builder().execute_crosstab_task 

        results = {}
        for period, json_tasks in self.json_tasks_by_periods.items():
            start = time.perf_counter()

            # ШАГ 1. Задаём период для выгрузки данных
            date_filter = self.periods[period]
            exp_serv = ExportService(date_filter)

            export_func = (
                exp_serv.export_by_days if self.slices == 'по дням'
                else exp_serv.export_period
            )
            export = partial(
                exp_serv.export_one,
                export_func = export_func,
                statistics = [self.statistic],
                executor = executor_task,
            )

            period_results = {}

            with ThreadPoolExecutor(max_workers = 8) as executor:
                futures = {
                    executor.submit(export, bca, task_json): bca
                    for bca, task_json in json_tasks.items()
                }
                for future in as_completed(futures):
                    bca, df = future.result()
                    period_results[bca] = df
            
            end = time.perf_counter()
            print(Color.BLUE + f'✅ 🏁 Время расчета задач по факту вышло: {((end - start) / 60.):0.2f} мин.' + Color.END)

            # ШАГ 4. Итоговый датафрейм с выгрузкой для одного периода
            res_df = pd.concat(period_results.values(), ignore_index = True)

            # ШАГ 5. Проверка наличия колонки перед to_numeric
            if self.statistic in res_df.columns:
                res_df[self.statistic] = pd.to_numeric(
                    res_df[self.statistic], errors = 'coerce'
                )
                num_cols = res_df.select_dtypes(include = 'number').columns
                res_df[num_cols] = res_df[num_cols].fillna(0)
            
            # ШАГ 4. Переименование локальных каналов. Нужно для того, чтобы совместить с референсной таблицей каналов-городов.
            values = ['ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)', 'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)']
            mapping = {
                'ТЕЛЕКАНАЛ 78 (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ 78 САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
                'САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)': 'ТЕЛЕКАНАЛ САНКТ-ПЕТЕРБУРГ (САНКТ-ПЕТЕРБУРГ)',
            }

            present = res_df.loc[
                res_df['tvCompanyName'].isin(values), 'tvCompanyName'
            ].unique()

            if len(present) == len(values):
                print(f"Делаю замену для обоих каналов: {list(present)}")
            elif present.size:
                print(f"Найден только: {list(present)}")
            else:
                print("Ни одного из значений нет — замена не нужна")

            if present.size:
                res_df['tvCompanyName'] = res_df['tvCompanyName'].replace(mapping)

            from IPython.display import display
            display(res_df.head())

            # ШАГ 6. Оставляем только прогнозируемые каналы-города
            final_period_df = pd.DataFrame()

            # Если выгрузка по дням, то для каждого дня и ЦА отбираем только нужные каналы-города
            if by_days:
                final_period_df = self._select_reference_channels(res_df, reference_names, 'Date')

            # Если выгрузка за период или по месяцам, то только для каждого ЦА делается отбор нужных каналов-городов
            else:
                found_parts = []

                for bca in res_df['ЦА'].unique():
                    table = res_df[res_df['ЦА'] == bca]
                    found_parts.append(table[table['tvCompanyName'].isin(reference_names)])

                    missing = reference_names - set(table['tvCompanyName'])
                    if missing:
                        print(f"Для '{bca}' нет в reference: {sorted(missing)}")
                
                final_period_df = pd.concat(found_parts).reset_index(drop = True)
                

            # ШАГ 7. Переименование колонки статистики

            # Если выгрузка по месяцам
            if self.slices == 'по месяцам':
                column_name = period
                # Переименовываем колонку со статистикой в названием периода (например, "Январь 2025") и перемещаем ее в самый конец
                final_period_df = (
                    final_period_df
                    .rename(columns = {self.statistic: column_name})
                    .pipe(lambda d: d[[c for c in d.columns if c != column_name] + [column_name]])
                )
            
            # Если выгрузка за период
            elif self.slices == '':
                col = self.stat_rename.get(self.statistic, self.statistic)

                # Переименовываем колонку со статистикой и перемещаем ее в самый конец
                final_period_df = (
                    final_period_df
                    .rename(columns = {self.statistic: col})
                    .pipe(lambda d: d[[c for c in d.columns if c != col] + [col]])
                )

            results[period] = final_period_df.reset_index(drop=True)


        if self.slices == 'по месяцам':
            keys = ['tvCompanyName', 'regionName', 'ЦА']
            exported_df = reduce(
                lambda left, right: pd.merge(left, right, on = keys, how = 'inner'),
                results.values(),
            )
        else:
            exported_df = pd.concat(results.values(), ignore_index = True)

        exported_df = exported_df.rename(
            columns = {'tvCompanyName': 'Канал', 'regionName': 'Регион'}
        )

        # ЕСЛИ ПО ДНЯМ
        if by_days:

            value_col = self.statistic
            if self.slices == '':
                value_col = self.stat_rename.get(self.statistic, self.statistic)

            results_dict = {}
            for bca, grp in exported_df.groupby('ЦА'):
                pivoted = grp.pivot(
                    index = 'Date', columns = 'Канал', values = value_col
                )

                pivoted_sorted = (
                    pivoted
                    .reset_index()
                    .assign(Date = lambda d: pd.to_datetime(d['Date'], errors = 'coerce'))
                    .dropna(subset = ['Date'])
                    .sort_values('Date')
                    .assign(Date = lambda d: d['Date'].dt.strftime('%Y-%m-%d'))
                    .rename(columns = {'Date': 'Дата'})
                )

                # FIX 5: NaN -> 0 (по умолчанию включено; убери, если NaN значащие)
                num_cols = pivoted_sorted.select_dtypes(include = 'number').columns
                pivoted_sorted[num_cols] = pivoted_sorted[num_cols].fillna(0)

                results_dict[bca] = pivoted_sorted.reset_index(drop = True)

            # ШАГ 9. Сохранение в выходной файл
            # Сохранение в выходной файл выгруженных данных
            Builder().save_tables_to_excel(results_dict, output_filepath, 'Дата')
            return results_dict

        else:
            # Задаем ширину колонок в выходном файле
            column_configs = []
            for col in exported_df.columns:
                series = exported_df[col]

                if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
                    column_configs.append({'header': col, 'width': 16.0, 'format': 'number'})
                else:
                    # текстовые — задаём ширину по имени, иначе дефолт
                    width = {'Канал': 30.0, 'Регион': 20.0, 'ЦА': 12.0}.get(col, 18.0)
                    column_configs.append({'header': col, 'width': width, 'format': 'text'})

            # Сохранение в выходной файл
            out_path = Path(output_filepath)
            out_path.parent.mkdir(parents = True, exist_ok = True)

            column_configs = [
                {'header': 'Канал',       'width': 30.0, 'format': 'text'},
                {'header': 'Регион',      'width': 20.0, 'format': 'text'},
                {'header': 'ЦА',          'width': 12.0, 'format': 'text'},
                {'header': 'Январь 2026', 'width': 16.0, 'format': 'number'},
            ]

            try:
                with pd.ExcelWriter(out_path, engine = 'xlsxwriter') as writer:
                    Builder().make_style_of_table(
                        writer = writer,
                        df = exported_df,
                        sheet_name = 'Итог',
                        column_configs = column_configs,
                        date_columns = [],      # ← дат нет, чтобы «Дата» случайно не подхватилась
                    )

            except Exception as e:
                print(f"❌ Не удалось сохранить файл {out_path}: {e}")
                raise
            else:
                print('\n' + f"✅ Файл сохранён: {out_path}")
        return exported_df.reset_index(drop = True)
    

    