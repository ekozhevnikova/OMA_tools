import pandas as pd
import numpy as np
from datetime import date, datetime
import glob
import os
import re
from OMA_tools.io_data.colors import *
from OMA_tools.federal.fed_comments.fed_postprocessing import Federal_Postprocessing



class Federal_Preprocessing:
    """
        Класс для ПредОбработки данных, необходимых для генерации комментариев.
    """
    def __init__(self, df):
        self.df = df
    

    @staticmethod
    def actualize_comments_file(filepath_comments_full: str, output_filepath: str, n: int = 1):
        """
            Метод для предварительно актуализации файла "Комментарии питон.xlsx". 
            Требуется для того, чтобы вручную не вставлять новые или заполненные комментарии обновлялись автоматически перед новым запуском.
            В файл записываются комментарии за последний месяц.

            Параметры:
            ----------
            filepath_comments_full: str
                Путь к файлу с фулл-комментариями
            output_filepath: str
                Путь к файлу с комментариями, которые генерируются через питон
            n: int
                Количество последних месяцев, которые будут записываться в файл перед генерацией комментариев.
            
            Returns:
            ----------

        """
        today = pd.Timestamp.today().normalize()            # сегодня, без времени
        one_month_ago = today - pd.DateOffset(months = n)  # ровно 1 месяц назад

        # Чтение файла с фулл-комментариями. Из файла считаются только нужные колонки
        data_full = pd.read_excel(filepath_comments_full, usecols = [0, 1, 2, 3, 4, 5, 6])
        # Конвертация названий колонок на заглавную букву
        data_full.columns = data_full.columns.str.capitalize()

        data_full.rename(columns = {
                                list(data_full.columns)[3]: 'Изменение GRP', 
                                list(data_full.columns)[5]: 'Доп столбец'
                            },
                        inplace = True
        )

        # Замена Nan, None на пустую строку
        data_full = data_full.fillna('')
        data_full = data_full.replace(r'^\s*$', '', regex = True)

        data_full['Дата'] = pd.to_datetime(data_full['Дата'], errors = 'coerce')

        # Отбор комментариев за последний месяц
        df_recent = data_full[data_full['Дата'] >= one_month_ago]
        sorted_df_recent = df_recent.sort_values(['Дата']).reset_index(drop = True)

        str_cols = ['Канал', 'Месяц', 'Доп столбец', 'Комментарий']
        for str_col in str_cols:
            sorted_df_recent[str_cols].astype(str)

        sorted_df_recent['Изменение GRP'] = (
            pd.to_numeric(sorted_df_recent['Изменение GRP'], errors='coerce')
            .fillna(0.0)
            .astype('float64')
            .replace(0, '')
        )

        sorted_df_recent['Порог'] = (
            pd.to_numeric(sorted_df_recent['Порог'], errors='coerce')
            .fillna(0)
            .astype('int64')
            .replace(0, '')
        )

        sorted_df_recent['Дата'] = sorted_df_recent['Дата'].dt.strftime('%d.%m.%Y')

        # Сохраняем
        Federal_Postprocessing.make_style_of_table(
            filepath = output_filepath, 
            output_df = sorted_df_recent, 
            sheet_name = 'Sheet1'
        )


    @staticmethod
    def extract_date_from_filename(filename: str):
        """
            Функция для извлечения даты из файла с использованием регулярных выражений.
        """
        # Регулярное выражение для поиска даты в формате DD.MM.YYYY
        date_pattern = r'\((\d{2})\.(\d{2})\.(\d{4})\)'
        
        match = re.search(date_pattern, filename)
        if match:
            # Извлечение группы с найденной датой
            date_str = match.group(0)[1: -1]  # Убираем скобки
            # Преобразование строки в объект datetime
            return datetime.strptime(date_str, '%d.%m.%Y')
        else:
            raise ValueError("Дата не найдена в названии файла.")


    @staticmethod
    def read_cubik(filename: str, sheet_name: str = 'прогнозВИ') -> pd.DataFrame:
        """
            Функция для чтения данных из Федерального Кубика

            Параметры:
            ----------
                filename: str
                    Полный путь к файлу с данными из Федерального Кубика
                sheet_name: str
                    Имя листа, с которого будем брать данные. По умолчанию "прогнозВИ"

            Returns:
            ----------
                data_cubik: pd.DataFrame
                    Данные из Федерального кубика
        """
        try:
            data_cubik = pd.read_excel(filename, sheet_name = sheet_name, skiprows = 2)
        
            #Конвертация столбца с Датой выгрузки в формат даты
            data_cubik['Дата историрования'] = pd.to_datetime(data_cubik['Дата историрования'])
            
            old_dates = list(data_cubik['Дата историрования'])
            new_dates = []
            for i in range(len(old_dates)):
                new_date = old_dates[i].strftime('%Y-%m-%d')
                new_dates.append(new_date)
            data_cubik['Дата историрования'] = data_cubik['Дата историрования'].replace(old_dates, new_dates)
            
            #Сортировка значений в столбце с Периодом по возрастанию
            data_cubik.sort_values(by = 'Дата историрования', inplace = True)
            data_cubik.set_index('Дата историрования', inplace = True)
            
            #Замена формата значений на тип int
            for column in data_cubik.columns[1:]:
                data_cubik[column] = data_cubik[column].astype(float)
            
            #Конвертация названий столбцов в капс
            cols_transform = {}
            for col in list(data_cubik.columns):
                cols_transform[col] = col.upper()
            data_cubik.rename(cols_transform, axis = 'columns', inplace = True)
            
            #Переименование некоторых каналов
            data_cubik.rename({'ПЕРВЫЙ': 'ПЕРВЫЙ КАНАЛ', 
                            '5 КАНАЛ': 'ПЯТЫЙ КАНАЛ', 
                            'ТВ3': 'ТВ-3', 
                            'ТНТ4': 'ТНТ 4', 
                            '2Х2': '2X2',
                            'СТС ЛАВ': 'СТС LOVE'}, 
                            axis = 'columns', 
                            inplace = True)
            return data_cubik
        except FileNotFoundError:
            print('Файл с данными из Федерального кубика не найден! Пожалуйста, добавьте его в соответствующую папку!')
    
    
    def cut_data_cubik(self, start_date: str) -> pd.DataFrame:
        """
            Функция для выделения данных за определенный период для анализа из Федерального Кубика

            Параметры:
            ----------
                start_date:str
                    Дата в формате Год-месяц-день ('%Y-%m-%d')

            Returns:
            ----------
                need_data: pd.DataFrame
                    Обрезанный DataFrame из Федерального кубика
        """
        #Определение даты, начиная с которой будем смотреть изменения GRP
        #start_date = '2025-04-03 15:00:00'
        start_date = pd.to_datetime(start_date, format = '%Y-%m-%d')
        
        dates = self.df.index.to_list()
        idx_of_start_date = dates.index(start_date)
        
        #Обрезание DataFrame до нужной даты
        need_data = self.df.iloc[idx_of_start_date:]
        need_data.reset_index(inplace = True)
        return need_data
    

    @staticmethod
    def calculate_differencies(need_data: pd.DataFrame, df_limits: pd.DataFrame):
        """
            Функция для расчета изменений по дням, исходя из Федерального кубика.

            Параметры:
            ----------
                need_data: pd.DataFrame
                    Обрезанные данные из Федерального кубика
                df_limits: pd.DataFrame
                    Таблица с порогами

            Returns:
            ----------
                general_dict_by_dates: dict
                    Словарь датафреймов с изменениями по дням для каждого канала.
                by_dates_need_comment_dict: dict
                    Словарь датафреймов с изменениями по дням для каждого канала, приведенный к определенному виду.
                        Ключ: год, по которому обнаружены изменения по каналам; 
                        Значение: датафрейм с изменениями.
        """
        def round_half_up(x):
            return int(x + 0.5)

        data_full_by_days = {}
        for column in need_data.columns[2:]:
            df = need_data[['Дата историрования', 'ПЕРИОД', column]]
            
            data_with_difference_by_dates = {}
            
            for i in range(1, len(df)):  # Начинаем с 1, т.к. i > 0
                current_date = pd.to_datetime(df.iloc[i]['Дата историрования'])
                current_period = df.iloc[i]['ПЕРИОД']
                current_grp = df.iloc[i][-1]

                # Ищем предыдущий день с тем же периодом
                for j in range(i - 1, -1, -1):
                    prev_date = pd.to_datetime(df.iloc[j]['Дата историрования'])
                    prev_period = df.iloc[j]['ПЕРИОД']
                    
                    if (prev_period == current_period and 
                        (current_date - prev_date).days == 1):
                        
                        diff = int(round_half_up(current_grp) - round_half_up(df.iloc[j][-1]))
                        
                        # СОЗДАЕМ НОВЫЙ СЛОВАРЬ ДЛЯ КАЖДОЙ НАЙДЕННОЙ ПАРЫ
                        dict_difference = {
                            'Канал': column,
                            'Месяц': f'{current_period}', 
                            'Дата': current_date.strftime('%Y-%m-%d'),
                            'Изменение GRP': diff,
                            'Flag': np.abs(diff) > int(df_limits[column])
                        }
                        
                        # УНИКАЛЬНЫЙ КЛЮЧ ДЛЯ КАЖДОЙ ПАРЫ
                        key = f"{i}_{j}"
                        data_with_difference_by_dates[key] = dict_difference
                        break  # Прерываем после нахождения ближайшего предыдущего дня
            
            df_difference_per_day = pd.DataFrame(data_with_difference_by_dates).T
            if not df_difference_per_day.empty:
                df_difference_per_day.dropna(inplace = True)
                df_difference_per_day.sort_values(by = 'Месяц', inplace = True)
            
            data_full_by_days[column] = df_difference_per_day

        # Объединение результатов
        results_by_dates = []
        for channel in data_full_by_days:
            if not data_full_by_days[channel].empty:
                results_by_dates.append(data_full_by_days[channel])

        general_df_by_dates = pd.concat(results_by_dates).reset_index(drop = True) if results_by_dates else pd.DataFrame()
        
        # Поиск уникальных лет в таблице
        unique_years = Federal_Preprocessing.get_years_from_table(general_df_by_dates)

        # Создаем словарь, в котором ключ: уникальный год, значение: датафрейм с изменениями по дням
        general_dict_by_dates = {
                year: general_df_by_dates[general_df_by_dates['Месяц'].str.endswith(f"'{(str(year))[-2:]}")].copy()
                for year in unique_years
            }

        # Создаем словарь для хранения изменений по дням каналов, которые вылетели за порог
        by_dates_need_comment_dict = {}

        for year, by_dates in general_dict_by_dates.items():
            
            #Отбор каналов и дат, которые вылетели за порог
            by_dates_need_comment = by_dates.loc[(by_dates['Flag'] == True)]
            by_dates_need_comment = by_dates_need_comment.reset_index(drop = True)
            by_dates_need_comment['Дата'] = pd.to_datetime(by_dates_need_comment['Дата'], format = '%Y-%m-%d').dt.strftime('%Y-%m-%d')
            by_dates_need_comment['Дата'] = pd.to_datetime(by_dates_need_comment['Дата'])
            
            by_dates_need_comment_dict[year] = by_dates_need_comment

        return general_dict_by_dates, by_dates_need_comment_dict
    
    
    def calculate_accumulated_diff(self, general_df_by_dates: dict, df_limits: pd.DataFrame) -> pd.DataFrame:
        """
            Функция для расчета накопленных изменений за несколько дней.

            Параметры:
            ----------
                general_df_by_dates: dict
                    Словарь с изменениями по дням, согласно данным из Федерального кубика
                df_limits: pd.DataFrame
                    Таблица с порогами

            Returns:
            ----------
                df_summ_need_comment: pd.DataFrame
                    Таблица с накопленными изменениями за определенный период
        """
        dates = self.df.index.to_list()
        #Сбор суммарнных изменений за период в единый DataFrame
        summed_data = general_df_by_dates.groupby(['Канал', 'Месяц'], as_index = False)['Изменение GRP'].sum()
        flags = []
        for i in range(len(summed_data)):
            channel = summed_data.iloc[i]['Канал']
            flags.append(np.abs((summed_data.iloc[i]['Изменение GRP'])) > int(df_limits[channel]))
        summed_data['Flag'] = flags
        #Отбор каналов и дат, которые вылетели за порог
        df_summ_need_comment = summed_data.loc[(summed_data['Flag'] == True)]
        df_summ_need_comment = df_summ_need_comment.reset_index(drop = True)
        #Добавление столбца с датой и дальнейшее его преобразования
        df_summ_need_comment['Дата'] = dates[-1]
        df_summ_need_comment['Дата'] = pd.to_datetime(df_summ_need_comment['Дата'], format = '%Y-%m-%d').dt.strftime('%Y-%m-%d')
        df_summ_need_comment['Дата'] = pd.to_datetime(df_summ_need_comment['Дата'])
        #Установка столбцов в правильном порядке
        df_summ_need_comment = df_summ_need_comment[['Канал', 'Месяц', 'Дата', 'Изменение GRP', 'Flag']]
        df_summ_need_comment = df_summ_need_comment.sort_values(by = 'Месяц')
        return df_summ_need_comment


    @staticmethod
    def influence_out_house(kus_file: str):
        """
            Функция для чтения файла с коэффициентами внедома

            Параметры:
            ----------
                kus_file: str
                    Путь к файлу с прогнозом КУСа.

            Returns:
            ----------
                KUS_koeff_cleaned: pd.DataFrame 
                    Таблица c коэффициентами внедома
        """
        try:
            KUS_koeff = pd.read_excel(kus_file, sheet_name = 'коэф.внедом', skiprows = 2)
            KUS_koeff = KUS_koeff[['Канал', 'январь.2', 'февраль.2', 'март.2', 'апрель.2', 'май.2',
                'июнь.2', 'июль.2', 'август.2', 'сентябрь.2', 'октябрь.2', 'ноябрь.2',
                'декабрь.2']]
            KUS_koeff_cleaned = KUS_koeff.dropna() 
            
            KUS_koeff_cleaned.rename(columns = {
                'январь.2': 'Январь.2',
                'февраль.2': 'Февраль.2',
                'март.2': 'Март.2',
                'апрель.2': 'Апрель.2',
                'май.2': 'Май.2',
                'июнь.2': 'Июнь.2',
                'июль.2': 'Июль.2',
                'август.2': 'Август.2',
                'сентябрь.2': 'Сентябрь.2',
                'октябрь.2': 'Октябрь.2',
                'ноябрь.2': 'Ноябрь.2',
                'декабрь.2': 'Декабрь.2'
                },
                inplace = True)
            
            KUS_koeff_cleaned['Канал'] = KUS_koeff_cleaned['Канал'].str.upper()
            
            #Изменение столбца с каналами
            channels_need_replace = {
                        '2Х2': '2X2',
                        '5 КАНАЛ': 'ПЯТЫЙ КАНАЛ',
                        'ПЕРВЫЙ': 'ПЕРВЫЙ КАНАЛ',
                        'СТС ЛАВ': 'СТС LOVE',
                        'ТВ3': 'ТВ-3',
                        'ТНТ4': 'ТНТ 4'
                    }
            channels_old = list(KUS_koeff_cleaned['Канал'])
            channels_new = []
            for i in range(len(channels_old)):
                channels_new.append(channels_old[i].upper())
            KUS_koeff_cleaned['Канал'] = KUS_koeff_cleaned['Канал'].replace(channels_old, channels_new)
            KUS_koeff_cleaned['Канал'].replace(channels_need_replace, inplace = True)

            try:
                extracted_date = Federal_Preprocessing.extract_date_from_filename(kus_file)
                extracted_date_ = pd.to_datetime(extracted_date)
            except ValueError as e:
                print('Дата не найдена.')
            return KUS_koeff_cleaned, extracted_date_
        except FileNotFoundError:
            print('Файл с прогнозом КУСа не найден! Пожалуйста, добавьте его в соответствующую папку!')
    
    
    @staticmethod
    def find_data_file(
        folder_path: str, 
        start_date: str, 
        desired_year: int, 
        param: str
    ) -> str:
        """
            Метод для поиска нужного файла со сравнением прогнозов а также с прогнозом КУС.
                - Для метода "КУС" поиск производится по году, на который строится прогноз.
                - Для метода "Сравнение прогнозов" поиск производится по файлам исключительно формата .xlsm.
                  Поиск файла производится, исходя из желаемого года и даты старта.
        """
        # НОВЫЙ КУСОК
        # Определяем сегодняшний месяц и год
        today = date.today()
        current_year = today.year
        current_month = today.month
        # КОНЕЦ НОВОГО КУСКА


        if param not in ['Сравнение прогнозов', 'КУС']:
            raise ValueError("Метод должен быть 'Сравнение прогнозов' или 'КУС'.")
        
        start_date_copy = start_date
                             
        if param == 'Сравнение прогнозов':
            start_date_copy = pd.to_datetime(start_date_copy)

            for file in os.listdir(folder_path):
                
                if 'Сравнение прогнозов' in file and file.endswith('.xlsm'):
                    
                    #try:
                    file_path = os.path.join(folder_path, file)
                    df = pd.read_excel(file_path, skiprows = 2, sheet_name = 'Сводная')
                    y_comp = int(df.iloc[1]['Год'])
                    s_comp = df.iloc[0]['Год']
                    start_comp = pd.to_datetime(s_comp)
                    
                    # Исправлено: используем параметры функции
                    if desired_year == y_comp and start_date_copy == start_comp:
                        print('Найден подходящий файл: ' + Color.BOLD + f'{file}' + Color.END)
                        return file_path

            return None

        elif param == 'КУС':

            #Создаем путь до файла с прогнозом КУС, основываясь на обрабатываем году.
            #folder_path_modified = folder_path + str(desired_year) + '/'
            # Преобразуем start_date в объект datetime
            try:
                start_date_obj = datetime.strptime(start_date, '%d.%m.%Y')
            except ValueError:
                # Пробуем другие форматы даты
                try:
                    start_date_obj = datetime.strptime(start_date, '%Y-%m-%d')
                except ValueError:
                    print(f"Ошибка: Не удалось преобразовать дату '{start_date}' в формат datetime")
                    return None
            
            valid_files = []
            
            for file in os.listdir(folder_path):
                # Ищем файлы, которые содержат KUS и имеют расширение .xlsx
                if 'KUS' in file and file.endswith('.xlsx'):
                    file_path = os.path.join(folder_path, file)
                    
                    try:
                        # Получаем дату модификации файла
                        mod_timestamp = os.path.getmtime(file_path)
                        mod_date = datetime.fromtimestamp(mod_timestamp)
                        
                        # Вычисляем разницу в днях
                        date_diff = abs((mod_date - start_date_obj).days)

                        # НОВЫЙ КУСОК
                        # Определяем, нужно ли брать самый свежий файл из папки
                        take_latest = desired_year > current_year and current_month == 12

                        if take_latest:
                            print(
                                '\n' + Color.BOLD + Color.DEEP_PINK + f'Сейчас Декабрь {current_year} года. ' + Color.END +'\n' + \
                                f'Буду использовать самый свежий файл с прогнозом КУС на {current_year + 1} год, который есть на данный момент.')
                            
                            # Берём самый свежий файл из папки
                            folder = os.path.dirname(file_path)
                            candidates = [
                                os.path.join(folder, f)
                                for f in os.listdir(folder)
                                if os.path.isfile(os.path.join(folder, f))
                            ]
                            # Самый свежий по дате модификации
                            file_path = max(candidates, key=os.path.getmtime)

                            # Пересчитываем дату/разницу под новый файл
                            mod_timestamp = os.path.getmtime(file_path)
                            mod_date = datetime.fromtimestamp(mod_timestamp)
                            date_diff = abs((mod_date - start_date_obj).days)
                        
                        # Проверяем, что дата модификации отличается не более чем на неделю
                        if date_diff > 7 and not take_latest:
                            #print(f"Файл {file} пропущен: дата модификации {mod_date.strftime('%d.%m.%Y')} отличается от {start_date} на {date_diff} дней (>7)")
                            continue
                        
                        # Читаем файл для проверки года
                        KUS_forecast = pd.read_excel(file_path, sheet_name = 'было-стало', skiprows = 5, nrows = 3)
                        
                        # Вычленяем год из файла
                        forecast_year = int(re.findall(r'\d+', KUS_forecast.columns[13])[0])
                        
                        if desired_year == forecast_year:
                            valid_files.append({
                                'path': file_path,
                                'name': file,
                                'mod_date': mod_date,
                                'diff': date_diff,
                                'mod_timestamp': mod_timestamp
                            })
                            #print(f"Найден подходящий файл KUS: {file} (модифицирован {mod_date.strftime('%d.%m.%Y')}, разница {date_diff} дн.)")
                        else:
                            print(f"Файл {file} пропущен: год прогноза {forecast_year} не соответствует желаемому {desired_year}")
                            
                    except Exception as e:
                        print(Color.BOLD + Color.RED + f"❌ Ошибка при обработке файла {file}: {e}" + Color.END)
                        continue
            
            if not valid_files:
                print(f"Не найден подходящий файл KUS за {desired_year} год с датой модификации ±7 дней от {start_date}")
                return None
            
            # Выбираем файл с минимальным отклонением по дате
            if len(valid_files) == 1:
                selected_file = valid_files[0]
                print(f"\n ✅ Выбран файл: " + Color.BOLD + f"{selected_file['name']}" + Color.END)
            else:
                # Сортируем по отклонению (чем меньше, тем лучше)
                valid_files.sort(key = lambda x: x['diff'])
                selected_file = valid_files[0]
                print(f"\nНайдено несколько файлов. Выбран файл с минимальным отклонением ({selected_file['diff']} дн.): {selected_file['name']}")
            
            print(f"   Дата модификации: {selected_file['mod_date'].strftime('%d.%m.%Y')}")
            return selected_file['path']
                            
        return None
    

    @staticmethod
    def get_years_from_table(df, column: str = 'Месяц', century: int = 2000) -> list:
        """
            Извлекает уникальные годы из столбца "Месяц". На выходе формирует список из всевозможных лет.

            Параметры:
            ----------
                df: pd.DataFrame
                    Таблица, в которой собираемся производить поиск уникальных лет
                century: int
                    Текущий век. По умолчанию предполагается, что 21 век.
                column: str
                    Название столбца, в котором будем производить поиск. По умолчанию столбец с названием "Месяц".
                    Месяц записан в виде "Январь'25".
            Returns: 
            ----------
                list: 
                    Cписок из уникальных лет, отсортированных в порядке увеличения.
        """        
        years = set()
        
        for month_str in df[column]:
            
            try:
                # Разделяем строку на месяц и год
                year_part = month_str.split("'")[1]
                
                # Преобразуем в полный год (предполагаем 21 век)
                full_year = century + int(year_part)
                years.add(full_year)
                
            except (IndexError, ValueError):
                continue
        
        if len(years) > 1:
            print(f'Найдено {len(years)} уникальных года: {sorted(list(years))}')

        elif len(years) == 1:
            print(f'Найден {len(years)} уникальный год: {sorted(list(years))}')
            
        return sorted(list(years))