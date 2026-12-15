import numpy as np
import pandas as pd
import xlsxwriter
from pathlib import Path
from IPython.display import display
from datetime import date, datetime, timedelta
from dateutil.relativedelta import relativedelta
import calendar

from OMA_tools.regions.data_extraction.export_data import Builder
from OMA_tools.io_data.colors import *

import warnings
warnings.filterwarnings('ignore')


MONTHS = {
    1: 'Январь', 2: 'Февраль', 3: 'Март', 4: 'Апрель',
    5: 'Май', 6: 'Июнь', 7: 'Июль', 8: 'Август',
    9: 'Сентябрь', 10: 'Октябрь', 11: 'Ноябрь', 12: 'Декабрь'
}

VK_DICT = {
    'ЕРК': 'все 25-49',
    'ЖРК': 'ж 25-49',
    'МРК': 'м 25-49',
    'ДРК': 'все 4-40',
}


class ThematicConstants:
    """
        Класс с константами Тематического ТВ.
    """

    def __init__(self, guide_file: str):

        self.guide_file = guide_file

        self.guide_df_full = pd.read_excel(self.guide_file)

        file_path = Path(self.guide_file)
        mtime = file_path.stat().st_mtime
        self.date_modified = datetime.fromtimestamp(mtime).date()
        print(Color.DARK_RED + Color. BOLD + f"Дата модификации файла Справочника {self.date_modified.strftime('%Y-%m-%d')}" + Color.END + '\n')


    @property
    def load_guide_file(self):
        """
            Метод для загрузки справочника Тематических каналов.
        """
        need_columns = ['Канал', 'Название канала в VIMB', 'ID канала VIMB', 'ЕРК', 'ЖРК', 'МРК', 'ДРК']
        guide_df = self.guide_df_full[need_columns].reset_index(drop = True)
        return guide_df

    
    @property
    def load_channels_id(self):
        """
            Метод для загрузки справочника Тематических каналов.
        """
        channels_id = np.array(self.guide_df_full['ID канала Mediascope']).tolist()
        data_id = list(map(lambda x: str(x), channels_id))
        company_filter = f'tvCompanyId IN ({", ".join(data_id)})'
        return company_filter


    def _get_previous_month_date(self, months_ago = 1):
        """
            Внутренний метод для вычисления прошлого месяца.
        """
        target_date = datetime.now() - relativedelta(months = months_ago)
        return target_date.year, target_date.month
    

    @property
    def  generate_period(self):
        """
            Метод для генерации периода для выгрузки данных
        """
        date_filter = None

        today = date.today()

        if today.month != 1:
            print(Color.BOLD + Color.BLUE + f"Текущий месяц не Январь" + Color.END)
            
            current_year, prev_month = self._get_previous_month_date(1)
            start_of_prev_month = f'{current_year}-{prev_month:02d}-01'

            last_day_prev_month = calendar.monthrange(current_year, prev_month)[1]
            stop_of_prev_month = f'{current_year}-{prev_month:02d}-{last_day_prev_month}'

            date_filter = [(start_of_prev_month, stop_of_prev_month)]
        
        elif today.month == 1:
            print(Color.BOLD + Color.BLUE + f"Текущий месяц Январь" + Color.END)

            prev_year, prev_month = self._get_previous_month_date(1)
            start_of_prev_month = f'{prev_year}-{prev_month:02d}-01'

            last_day_prev_month = calendar.monthrange(prev_year, prev_month)[1]
            stop_of_prev_month = f'{prev_year}-{prev_month:02d}-{last_day_prev_month}'

            date_filter = [(start_of_prev_month, stop_of_prev_month)]
        
        return date_filter
    


class CheckMatch:
    """
        Класс для проверки, что каналы в истории совпадают с названиями каналом в Справочнике Тематическое ТВ.
    """
    def __init__(self,  thematic: ThematicConstants):
        self.thematic = thematic
        self.guide_df_full = thematic.guide_df_full   # для удобства
        self.date_modified = thematic.date_modified
    

    def compare_channels(
            self, 
            df_guide: pd.DataFrame, 
            df_hist: pd.DataFrame, 
            id_col: str = 'ID канала VIMB', 
            name_col: str = 'Канал'
        ) -> dict:
        """
            Метод для проверки схожести названий каналов Тематического ТВ в Справочнике и файле с историей.

            Параметры:
            ----------
                df_guide: pd.DataFrame
                    Таблица справочник
                df_hist: pd.DataFrame
                    Таблица с историей
                id_col: str
                    Название колонки с ID канала
                name_col:
                    Название колонки с названием канала
            
            Returns:
            ----------
                dict: словарь с несоответствиями
        """
        only_in_guide = pd.DataFrame()
        only_in_hist = pd.DataFrame()
        res = pd.DataFrame()

        a = df_guide[[id_col, name_col]].drop_duplicates()
        b = df_hist[[id_col, name_col]].drop_duplicates()

        merged = a.merge(b, on = id_col, how = 'outer',
                        suffixes = ('_df_guide', '_df_hist'), indicator = True)

        only_in_guide = merged[merged['_merge'] == 'left_only']
        only_in_hist = merged[merged['_merge'] == 'right_only']

        both = merged[merged['_merge'] == 'both']
        name_mismatch = both[both[f'{name_col}_df_guide'] != both[f'{name_col}_df_hist']]

        ok = only_in_guide.empty and only_in_hist.empty and name_mismatch.empty

        if ok:
            #print("✅ id и названия полностью совпадают")
            return None

        print("❌ Есть расхождения:")
        if not only_in_guide.empty:
            print(
                f"\nТолько в СПРАВОЧНИКЕ. Новые каналы:  " + \
                Color.TEAL + f"{', '.join(map(str, sorted(list(only_in_guide[name_col + '_df_guide']))))}" + \
                Color.END + '\n' + Color.RED + "Требуется выгрузить новые каналы из БД Mediascope!" + Color.END
            )
            display(only_in_guide[[id_col, f'{name_col}_df_guide']])

        if not only_in_hist.empty:
            print(
                "\nТолько в ИСТОРИИ. Каналы, которые отсутствуют в Справочнике, но есть в файле с Историей. " + \
                Color.RED + "Проверьте данные!" + Color.END + '\n' + \
                Color.TEAL + f"{', '.join(map(str, sorted(list(only_in_hist[name_col + '_df_hist']))))}" + Color.END
            )
            display(only_in_hist[[id_col, f'{name_col}_df_hist']])

        if not name_mismatch.empty:
            print(f"\nРазные названия при одинаковом id. Количество: {len(name_mismatch)} шт.:")

            res = name_mismatch[[id_col, f'{name_col}_df_guide', f'{name_col}_df_hist']].reset_index(drop = True)
            res.rename(columns = {
                            f'{name_col}_df_guide': 'Справочник',
                            f'{name_col}_df_hist': 'История'
                        },
                    inplace = True
            )
            display(res)

        return {
                    'only_in_guide': only_in_guide,
                    'only_in_hist': only_in_hist,
                    'mismatch': res
            }


    def map_channel_names_to_guide(self, mismatch_df: pd.DataFrame, data_hist: pd.DataFrame) -> pd.DataFrame:
        """
            Метод для замены названий телеканалов в истории, основываясь на НОВЫХ данных из справочника.

            Параметры:
            ----------
                mismatch_df: pd.DataFrame
                    Таблица с найденными несоответствиями.
                data_hist: pd.DataFrame
                    Таблица, в которой будем исправлять возникшие неточности.
            
            Returns:
            ----------
                data_hist: pd.DataFrame
                    Исходная преобразованная таблица 
        """
        for m in range(len(mismatch_df)):
            channel_name_old = mismatch_df.iloc[m]['История']        # Старое название канала, взятое из таблицы с Историей
            channel_name_new = mismatch_df.iloc[m]['Справочник']     # Новое название канала из Справочника
            channel_id_new = mismatch_df.iloc[m]['ID канала VIMB']   # ID канала из Справочника

            for i in range(len(data_hist)):
                channel_name_hist = data_hist.iloc[i]['Канал']       # Название канала из таблицы с Историей

                if channel_name_old == channel_name_hist:
                    # Замена названия канала на НОВОЕ (которое приведено в Справочнике)
                    data_hist.at[i, 'Канал'] = channel_name_new
                    # Замена ID канала на НОВОЕ (которое приведено в Справочнике)
                    data_hist.at[i, 'ID канала VIMB'] = channel_id_new
        return data_hist
    


    def write_df_to_worksheet(self, workbook, df: pd.DataFrame, sheet_name: str, n: int = 1):
        """
            Метод записывает один DataFrame на новый лист
            переданного workbook со всеми форматами, условным форматированием,
            закреплением и шириной колонок.

            Параметры:
            ----------
                workbook: xlsxwriter.Workbook
                    Уже открытый workbook.
                df: pd.DataFrame
                    Датафрейм для записи.
                sheet_name: str
                    Название листа (обрезается до 31 символа).
                n: int
                    Количество столбцов, которое мы замораживаем
        """
        # Очищаем данные
        df_clean = df.copy()
        df_clean = df_clean.where(pd.notnull(df_clean), None)
        df_clean = df_clean.replace([np.inf, -np.inf], None)

        # Создаем лист
        worksheet = workbook.add_worksheet(sheet_name[:31])

        # ============ ФОРМАТЫ ============
        header_fmt = workbook.add_format({
            'bold': True,
            'align': 'center',
            'valign': 'vcenter',
            'bg_color': '#D9E1F2',
            'border': 1,
            'border_color': '#4472C4',
            'font_size': 11,
            'font_name': 'Arial'
        })

        id_fmt = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'num_format': '0',          # целое число
            'font_size': 10,
            'font_name': 'Arial'
        })

        left_fmt = workbook.add_format({
            'align': 'left',
            'valign': 'vcenter',
            'font_size': 10,
            'font_name': 'Arial'
        })

        center_fmt = workbook.add_format({
            'align': 'center',
            'valign': 'vcenter',
            'num_format': '0.000000',
            'font_size': 10,
            'font_name': 'Arial'
        })

        zero_fmt = workbook.add_format({
            'bg_color': '#FFBDBD',
            'font_color': '#8B0000',
            'bold': False,
            'align': 'center',
            'valign': 'vcenter',
            'num_format': '0.000000',
            'font_size': 10,
            'font_name': 'Arial'
        })

        # ============ ЗАПИСЬ ДАННЫХ ============
        # ============ ОПРЕДЕЛЯЕМ, ЕСТЬ ЛИ КОЛОНКА ID ============
        id_col_idx = None
        for i, col_name in enumerate(df_clean.columns):
            if str(col_name) == 'ID канала VIMB':
                id_col_idx = i
                break

        # 1. Пишем заголовки (строка 0)
        for col_idx, col_name in enumerate(df_clean.columns):
            worksheet.write(0, col_idx, str(col_name), header_fmt)

        # 2. Пишем данные (начиная со строки 1)
        for row_idx, row in enumerate(df_clean.values, start=1):
            for col_idx, value in enumerate(row):
                if value is None or (isinstance(value, float) and np.isnan(value)):
                    continue

                if col_idx == id_col_idx:
                    try:
                        worksheet.write_number(row_idx, col_idx, int(value), id_fmt)
                    except (ValueError, TypeError):
                        worksheet.write(row_idx, col_idx, str(value), id_fmt)
                else:
                    try:
                        worksheet.write_number(row_idx, col_idx, float(value), center_fmt)
                    except (ValueError, TypeError):
                        worksheet.write(row_idx, col_idx, str(value), center_fmt)

        # ============ УСЛОВНОЕ ФОРМАТИРОВАНИЕ ============
        n_rows = len(df_clean)
        n_cols = len(df_clean.columns)

        if n_rows > 0 and n_cols > 1:
            worksheet.conditional_format(
                1, 1,
                n_rows, n_cols - 1,
                {
                    'type': 'cell',
                    'criteria': '==',
                    'value': 0,
                    'format': zero_fmt
                }
            )

        # ============ ЗАКРЕПЛЕНИЕ ============
        worksheet.freeze_panes(1, n)

        # ============ ШИРИНА КОЛОНОК ============
        for col_idx, col_name in enumerate(df_clean.columns):
            values = [str(col_name)]
            for row in df_clean.values:
                val = row[col_idx]
                if val is not None and not (isinstance(val, float) and np.isnan(val)):
                    values.append(str(val))

            max_len = max(len(v) for v in values) if values else 10
            worksheet.set_column(col_idx, col_idx, min(max_len + 2, 50))

        return worksheet


    def save_tables_with_xlsxwriter(self, dfs_dict: pd.DataFrame, filename: str, n: int = 1):
        """
            Сохраняет словарь {sheet_name: df} в один xlsx-файл
            с безопасным переименованием через временный файл.
        """
        base, ext = os.path.splitext(filename)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_filename = f"{base}_temp_{timestamp}{ext}"

        try:
            workbook = xlsxwriter.Workbook(temp_filename, {
                'nan_inf_to_errors': True,
                'constant_memory': True
            })

            for sheet_name, df in dfs_dict.items():
                self.write_df_to_worksheet(workbook, df, sheet_name, n=n)

            workbook.close()
            workbook = None

            try:
                if os.path.exists(filename):
                    try:
                        os.remove(filename)
                    except PermissionError:
                        new_filename = f"{base}_{timestamp}{ext}"
                        os.rename(temp_filename, new_filename)
                        print(f"✅ Файл сохранен как: {new_filename}" + "\n")
                        return new_filename

                os.rename(temp_filename, filename)
                print(f"✅ Файл сохранен как: {filename}" + "\n")
                return filename

            except Exception as e:
                print(f"⚠️ Не удалось переименовать: {e}")
                print(f"✅ Файл доступен как: {temp_filename}" + "\n")
                return temp_filename

        except Exception as e:
            print(f"❌ Ошибка: {e}")
            if os.path.exists(temp_filename):
                try:
                    os.remove(temp_filename)
                except:
                    pass
            raise

    

    def pipeline_checker(self, filepath_to_check: str, n: int = 2) -> dict:
        """
            Пайплайн для проверки корректности названий каналов.

            Параметры:
            ----------
                guide_filepath: str
                    Путь к файлу Справочник Каналы Тематическое ТВ
                filepath_to_check: str
                    Путь к файлу с историческими данными, в котором нужно проверить названия каналов и при необходимости произвести замену.
                n: int
                    Количество замороженных столбцов в выходном файле на каждом листе.
        """
        today = date.today()

        # ШАГ 2. Определяем, сколько дней назад изменялся файл Справочник относительно сегодняшней даты
        diff_days = (today - self.date_modified).days

        # Если изменение файла произошло меньше месяца назад, то производим преобразование данных
        if diff_days <= 30:
            print(Color.ORANGE + Color.BOLD + "Осуществляю сверку со Справочником" + Color.END)
            # ШАГ 3. Чтение данных из файла
            hist_data = pd.read_excel(filepath_to_check, sheet_name = None)

            # ШАГ 4. Поиск и замена несовпадающих названий
            for vk, df in hist_data.items():
                print(Color.BLUE + Color.BOLD + f"=== ПРОВЕРКА ДЛЯ {vk} ===" + Color.END)
                # Отбор каналов для выбранного ВК из Справочника
                guide = self.guide_df_full[self.guide_df_full[vk] == 1].reset_index(drop = True)
                guide = guide[['Название канала в VIMB', 'ID канала VIMB']]
                guide.rename(columns = {'Название канала в VIMB': 'Канал'}, inplace = True)

                # Поиск несовпадающих названий
                result_matching = self.compare_channels(guide, df)

                if result_matching is None:
                    print(Color.GREEN + Color.BOLD + f"Замен для {vk} не требуется." + Color.END + '\n')

                # Замена несовпадающих названий
                elif result_matching is not None:
                    if len(result_matching['mismatch']) > 0:
                        df = self.map_channel_names_to_guide(result_matching['mismatch'], df)
                        hist_data[vk] = df     
                        print(Color.ITALIC + f"Произведена успешная замена названий для {vk}" + Color.END + '\n')   
                    
            # ШАГ 5. Обновляем файл с историческими данными
            self.save_tables_with_xlsxwriter(hist_data, filepath_to_check, n = n)

        return hist_data


class ShareUpdater



        
    

    
    