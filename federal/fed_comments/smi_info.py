import pandas as pd
import numpy as np
import pymorphy3 as pmrph
import re
import math
from datetime import datetime, timedelta
from OMA_tools.io_data.colors import *


class SMI_info:
    """
        Класс для обработки файла от отдела СМИ по различным Переброскам - сокращениям.
    """
    def __init__(self, smi_filepath):
        self.smi_filepath = smi_filepath
    

    @staticmethod
    def round_number(match):
        """
            Метод для округления
        """
        return str(math.ceil(float(match.group())))


    @staticmethod
    def replace_numbers(comment):
        """
            Метод для замены чисел на целые с округлением
        """
        # Используем регулярное выражение для замены
        return re.sub(r'\d+\.\d+', SMI_info.round_number, comment)
    

    @staticmethod
    def sum_identical_sentences_in_text(text: str):
        """
            Объединение одинаковых предложений ВНУТРИ одного текста.
            Пример: "Сокращение рекламных объемов 30 GRP. Сокращение рекламных объемов 20 GRP." =>
            "Сокращение рекламных объемов 50 GRP."

            Параметры:
            ----------
                text: str
                    Строка, которую нужно преобразовать

            Returns:
            ----------
                str:
                    Преобразованная строка
        """
        if not text or not isinstance(text, str):
            return text
            
        parts = [p.strip() for p in text.split('. ') if p.strip()]
        if len(parts) <= 1:
            return text
            
        templates_values = []
        for part in parts:
            # Убираем "GRP" и точку в конце для чистоты
            part_clean = part.replace(' GRP.', '').replace(' GRP', '')
            # Ищем последнее число в строке
            numbers = re.findall(r'\d+', part_clean)
            if numbers:
                value = int(numbers[-1])
                # Шаблон - все до последнего числа
                template = re.sub(r'\d+\s*$', '', part_clean).strip()
                templates_values.append([template, value])
        
        if not templates_values:
            return text
            
        template_sum = {}
        for template, value in templates_values:
            template_sum[template] = template_sum.get(template, 0) + value
        
        united_sentences = [f'{template} {value} GRP' for template, value in template_sum.items()]
        return '. '.join(united_sentences) + '.'
    
    

    @staticmethod
    def merge_identical_rows(df: pd.DataFrame, group_columns: list = ['Канал', 'Дата', 'Месяц']) -> pd.DataFrame:
        """
            Объединение строк с одинаковыми ключами в таблице.
        """
        result_rows = []
        
        # Группировка строк
        df_sorted = df.sort_values(by = group_columns)
        grouped = df_sorted.groupby(group_columns)
        
        for (channel, date, month), group in grouped:
            if len(group) > 1:
                # Объединяем все комментарии из группы
                all_comments = ' '.join(group['Комментарий'].dropna().astype(str).tolist())
                merged_comment = SMI_info.sum_identical_sentences_in_text(all_comments)
                
                # Берем первую строку как основу
                base_row = group.iloc[0].copy()
                base_row['Комментарий'] = merged_comment
                
                # Дата осуществления = True, если хотя бы в одной строке True
                base_row['Дата осуществления'] = group['Дата осуществления'].any()
                
                result_rows.append(base_row)
            else:
                # Для одиночных строк просто применяем обработку (на случай нескольких предложений в одной ячейке)
                row = group.iloc[0].copy()
                if 'Комментарий' in row and pd.notna(row['Комментарий']):
                    row['Комментарий'] = SMI_info.sum_identical_sentences_in_text(str(row['Комментарий']))
                result_rows.append(row)
        
        return pd.DataFrame(result_rows)



    @staticmethod
    def combine_comments(group, flag_by_days: bool):
        """
            Функция, объединяющая комментарии по одинаковым каналам, месяцам и датам.
        """
        combined_comment = ' '.join(group['Комментарий'])

        if flag_by_days:
            return pd.Series({
                'Канал': group['Канал'].iloc[0],
                'Месяц': group['Месяц'].iloc[0],
                'Дата': group['Дата'].iloc[0],
                #'Дата из СМИ': group['Дата из СМИ'].iloc[0],
                'Комментарий': combined_comment,
                'Дата осуществления': group['Дата осуществления'].iloc[0]
            })
        else:
            return pd.Series({
                'Канал': group['Канал'].iloc[0],
                'Месяц': group['Месяц'].iloc[0],
                'Дата': group['Дата'].iloc[0],
                #'Дата из СМИ': group['Дата из СМИ'].iloc[0],
                'Комментарий': combined_comment
            })
    
    @staticmethod
    def combine_comments_by_days(group):
        return SMI_info.combine_comments(group, True)
    
    @staticmethod
    def combine_comments_by_periods(group):
        return SMI_info.combine_comments(group, False)

    
    def read_smi_file(self, channels_need_replace: dict, year: int):
        """
            Функция для чтения файла от отдела СМИ по переброскам.

            Параметры:
            ----------
                channel: str
                    Канал, по которому будем смотреть изменения Объемов.
                month: str
                    Месяц, по которому будем смотерть изменения Объемов.
                channels_need_replace: dict
                    Словарь каналов, которые нуждаются в замене имени.
                year: int
                    Год, по которому будем смотерть изменения Объемов.

            Returns:
            ----------
                volume_transfer_: DataFrame с изменениями обьемов по конкретному каналу, месяцу и Году.
            
        """
        channels_need_replace = {
            '2Х2': '2X2',
            '5 КАНАЛ': 'ПЯТЫЙ КАНАЛ',
            'ПЕРВЫЙ': 'ПЕРВЫЙ КАНАЛ',
            'СТС ЛАВ': 'СТС LOVE',
            'ТВ3': 'ТВ-3',
            'ТНТ4': 'ТНТ 4'
        }
        
        try:
            print('\n' + Color.NAVY + "Читаю файл по Переброскам-Сокращениям от отдела СМИ" + Color.END)
            data = pd.read_excel(self.smi_filepath, skiprows = 1, sheet_name = 'Итоги')

            # Сохраняем исходные индексы из файла (+3 для перевода в Excel строки)
            data['excel_row'] = data.index + 3

            data = data.loc[(data['Статус'] == 'реализовано') & (data['Год'] == year)]
            volume_transfer = data[[ 
                        'Канал', 
                        'Месяц', 
                        'Год', 
                        'GRP сокращено', 
                        'GRP открыто', 
                        'Итог GRP в регионы -', 
                        'Итог GRP из регионов +',
                        'Дата запуска переброски', 
                        'Дата осуществления переброски', 
                        'Комментарий',
                        'excel_row'  # Сохраняем номер строки
                        ]]
            volume_transfer = volume_transfer.loc[(volume_transfer['Комментарий'] != 'стратегическая переброска') & \
                                                  (volume_transfer['Комментарий'] != 'кросс-промо')
                                                  ]
            
            # Сохраняем исходные номера строк для фильтрованного DataFrame
            excel_rows = volume_transfer['excel_row'].tolist()
            
            #Изменение столбца с каналами
            channels_old = list(volume_transfer['Канал'])
            channels_new = []
            for i in range(len(channels_old)):
                channels_new.append(channels_old[i].upper())

            volume_transfer['Канал'] = volume_transfer['Канал'].replace(channels_old, channels_new)
            volume_transfer['Канал'].replace(channels_need_replace, inplace = True)
            
            #Изменение столбца с месяцем
            months_old = list(volume_transfer['Месяц'])
            months_new = []
            for i in range(len(months_old)):
                months_new.append(months_old[i].title())
            volume_transfer['Месяц'] = volume_transfer['Месяц'].replace(months_old, months_new)
            volume_transfer['Год'] = volume_transfer['Год'].astype(int)

            old_dates = list(volume_transfer['Дата осуществления переброски'])
            new_dates = []

            for i in range(len(old_dates)):
                try:
                    # Проверяем, является ли значение NaN или пустой строкой
                    if pd.isna(old_dates[i]) or str(old_dates[i]).strip() == '':
                        excel_row = excel_rows[i]
                        # Берем значение из столбца 'Дата запуска переброски'
                        launch_date = volume_transfer.iloc[i]['Дата запуска переброски']
                        
                        if pd.isna(launch_date) or str(launch_date).strip() == '':
                            # Если и там пусто, тогда выдаем сообщение об ошибке
                            error_msg = (
                                'Отдел СМИ забыл заполнить ячейки ' + Color.BOLD + "Дата осуществления переброски" + Color.END + \
                                ' и ' + Color.BOLD + "Дата запуска переброски" + Color.END +  ' в строке {excel_row}. ' + \
                                f'Пожалуйста, заполните их самостоятельно и сохраните файл, затем запустите код повторно.'
                            )
                            raise ValueError(error_msg)
                        else:
                            # Автоматически подставляем значение из 'Дата запуска переброски'
                            try:
                                if isinstance(launch_date, str):
                                    new_date = pd.to_datetime(launch_date).strftime('%Y-%m-%d')
                                else:
                                    new_date = launch_date.strftime('%Y-%m-%d')
                                new_dates.append(new_date)
                                print(
                                    'В строке ' + Color.BOLD + f'{excel_row}' + Color.END + ' автоматически заполнена ' + \
                                    Color.BOLD + '"Дата осуществления переброски"' + Color.END + \
                                    ' значением ' + Color.BOLD + f'"{new_date}"' + Color.END + ' из ' + \
                                    Color.BOLD + '"Дата запуска переброски"' + Color.END + '.'
                                )

                            except (ValueError, AttributeError) as e:
                                error_msg = (
                                    f'В строке {excel_row} не удалось преобразовать дату из столбца ' + \
                                    Color.BOLD + '"Дата запуска переброски"' + Color.END + '. ' + \
                                    f'Пожалуйста, проверьте формат даты в этой ячейке и исправьте его.'
                                )
                                raise ValueError(error_msg)
                    else:
                        # Если дата есть, пробуем преобразовать её обычным способом
                        if isinstance(old_dates[i], str):
                            new_date = pd.to_datetime(old_dates[i]).strftime('%Y-%m-%d')
                        else:
                            new_date = old_dates[i].strftime('%Y-%m-%d')
                        new_dates.append(new_date)

                except (ValueError, pd.errors.ParserError, AttributeError) as e:
                    excel_row = excel_rows[i]
                    error_msg = (
                        f'Ошибка при обработке даты в строке {excel_row}: {str(e)}. '
                        f'Пожалуйста, проверьте формат даты в столбцах "Дата осуществления переброски" и "Дата запуска переброски".'
                    )
                    raise ValueError(error_msg)

            volume_transfer['Дата осуществления переброски'] = volume_transfer['Дата осуществления переброски'].replace(old_dates, new_dates)

            # НОВЫЙ КУСОК
            return volume_transfer
        
        except FileNotFoundError:
            print('Файл с Перебросками-Сокращениями от СМИ не найден. Пожалуйста, добавьте его в соответствующую папку!')
    

    def calculate_volume_transfer(self, volume_transfer: pd.DataFrame, channel: str, month):
      
        volume_transfer_ = volume_transfer.loc[
            (volume_transfer['Месяц'] == month) & \
            (volume_transfer['Канал'] == channel)
        ].reset_index(drop = True)
        
        volume_transfer_['Комментарий'] = volume_transfer_['Комментарий'].apply(str)

        return volume_transfer_

    
    def get_volumes_comments(
            self, 
            smi_df: pd.DataFrame, 
            delta_df, 
            df_limits, 
            flag_by_days, 
            smi_criteria = 0.1
        ):
        """
            Функция для генерации комментариев по изменению объемов из файла от отдела СМИ (Новое)Переброски-сокращения.xlsm.
            Args:
                smi_df: pd.DataFrame
                    Таблица с перебросками от отдела СМИ
                delta_df: pd.DataFrame 
                    Таблица с изменениями по дням или накопленными изменениями из Федерального Кубика.
                year: int
                    Год по которому смотрим изменения.
                smi_criteria: float
                    Критерий, согласно которому изменения будет относиться к критическим или нет.
            Returns:
                result_df: pd.DataFrame 
                    Таблица с комментариями по изменению объемов на Федеральных каналах.
        """
        comments_full = {}
        for i in range(len(delta_df)):
            #Выделяем канал, месяц, дату из таблицы с изменениями по дням Фед. Кубик
            channel_1 = delta_df.iloc[i]['Канал']
            #Определение порога для канала
            limit = int(df_limits[channel_1])

            date_1 = pd.to_datetime(delta_df.iloc[i]['Дата']).strftime('%Y-%m-%d')
            #Выделяем номер месяца из даты
            moth_cubik_date = pd.to_datetime(delta_df.iloc[i]['Дата']).month
            day_cubik = pd.to_datetime(delta_df.iloc[i]['Дата']).day
            month_1 = str(delta_df.iloc[i]['Месяц']).split('\'')[0].title()
            delta_grp = delta_df.iloc[i]['Изменение GRP']
            #volume_transfer, channel_not_found = self.read_smi_file(channel_1, month_1, channels_need_replace, year)

            # НОВЫЙ КУСОК
            volume_transfer = self.calculate_volume_transfer(smi_df, channel_1, month_1)
            # КОНЕЦ НОВОГО КУСКА

            
            pattern_telemag = 'телемагазины'
            pattern_setka = 'корректировка сетки'
            comments = {}
            used_channels_dates = []

            for j in range(len(volume_transfer)):
                #Выделяем канал, месяц, дату из таблицы с изменениями Объемов
                channel_2 = volume_transfer.iloc[j]['Канал']
                month_2 = volume_transfer.iloc[j]['Месяц']

                date_2 = pd.to_datetime(volume_transfer.iloc[j]['Дата осуществления переброски']).strftime('%Y-%m-%d')
                #Выделяем номер месяца из даты осуществления переброски
                month_smi_date = pd.to_datetime(volume_transfer.iloc[j]['Дата осуществления переброски']).month
                day_smi = pd.to_datetime(volume_transfer.iloc[j]['Дата осуществления переброски']).day

                if channel_1 == channel_2 and month_1 == month_2 and (moth_cubik_date - month_smi_date) == 0.0 and (day_cubik - day_smi) < 3 and (day_cubik - day_smi) >= 0:
                    if delta_grp < 0:
                        grp_minus = volume_transfer.iloc[j]['GRP сокращено']
                        #Обработка случая, если в столбце 'GRP открыто' и интересующей строчке j не NaN
                        if not np.isnan(grp_minus):

                            if np.abs(grp_minus) >= limit * smi_criteria:

                                #Генерация комментариев для снятия телемагазинов
                                if re.search(pattern_telemag, volume_transfer.iloc[j]['Комментарий']):
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Размещение телемагазинов {(-1) * grp_minus} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Размещение телемагазинов {(-1) * grp_minus} GRP.'
                                        }
                                    
                                elif re.search(pattern_setka, volume_transfer.iloc[j]['Комментарий']):
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Корректировка сетки {(-1) * grp_minus} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Корректировка сетки {(-1) * grp_minus} GRP.'
                                        }

                                #Генерация комментариев для остальных случаев
                                else:
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Сокращение рекламных объемов {(-1) * grp_minus} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Сокращение рекламных объемов {(-1) * grp_minus} GRP.'
                                        }
                        #Обработка случая, если в столбце 'GRP открыто' и интересующей строчке j значение NaN
                        else:
                            grp_minus_ = volume_transfer.iloc[j]['Итог GRP в регионы -']
                            if not np.isnan(grp_minus_):
                                if np.abs(grp_minus_) >= limit * smi_criteria:
                                    if flag_by_days:
                                        comments = {
                                        'Канал': channel_2,
                                        'Дата': date_1,
                                        'Дата из СМИ': date_2,
                                        'Комментарий': f'Перераспределение в регионы {(-1) * grp_minus_} GRP.',
                                        'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                        'Канал': channel_2,
                                        'Дата': date_1,
                                        'Дата из СМИ': date_2,
                                        'Комментарий': f'Перераспределение в регионы {(-1) * grp_minus_} GRP.'
                                        }
        
                    elif delta_grp > 0:
                        grp_plus = volume_transfer.iloc[j]['GRP открыто']
                        #Обработка случая, если в столбце 'GRP открыто' и интересующей строчке j не NaN
                        if not np.isnan(grp_plus):
                            if grp_plus >= limit * smi_criteria:
                                #Генерация комментариев для размещения телемагазинов
                                if re.search(pattern_telemag, volume_transfer.iloc[j]['Комментарий']):
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Снятие телемагазинов {grp_plus} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Снятие телемагазинов {grp_plus} GRP.'
                                        }

                                elif re.search(pattern_setka, volume_transfer.iloc[j]['Комментарий']):
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Корректировка сетки {grp_plus} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Корректировка сетки {grp_plus} GRP.'
                                        }

                                #Генерация комментариев для остальных случаев
                                else:
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Дооткрытие рекламных объемов {grp_plus} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Дооткрытие рекламных объемов {grp_plus} GRP.'
                                        }
                        #Обработка случая, если в столбце 'GRP открыто' и интересующей строчке j значение NaN
                        else:
                            grp_plus_ = volume_transfer.iloc[j]['Итог GRP из регионов +']
                            if not np.isnan(grp_plus_):
                                if grp_plus_ >= limit * smi_criteria:
                                    if flag_by_days:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Перераспределение из регионов {grp_plus_} GRP.',
                                            'Дата осуществления': date_1 == date_2
                                        }
                                    else:
                                        comments = {
                                            'Канал': channel_2,
                                            'Дата': date_1,
                                            'Дата из СМИ': date_2,
                                            'Комментарий': f'Перераспределение из регионов {grp_plus_} GRP.'
                                        }
                #Заполнение итогового словаря с изменениями
                if comments:
                    channel_date = channel_2 + month_2 + date_2
                    if month_2 in comments_full.keys():
                        if not channel_date in used_channels_dates:
                            comments_full[month_2].append(comments)
                    else:
                        comments_full[month_2] = [comments]
                        used_channels_dates.append(channel_date)

        #Создание DataFrame с комментариями
        result = []
        for month, channel_comments in comments_full.items():
            df = pd.DataFrame(comments_full[month])
            df['Месяц'] = month
            if flag_by_days:
                df = df[['Канал', 'Месяц', 'Дата', 'Дата из СМИ', 'Комментарий', 'Дата осуществления']]
            else:
                df = df[['Канал', 'Месяц', 'Дата', 'Дата из СМИ', 'Комментарий']]
            result.append(df)

        #Если не нашлось релевантных данных
        if len(result) == 0:
            return pd.DataFrame()
        
        result_df = pd.concat(result)
        result_df['Дата'] = pd.to_datetime(result_df['Дата'], format = '%Y-%m-%d').dt.strftime('%Y-%m-%d')
        result_df['Дата'] = pd.to_datetime(result_df['Дата'])
        result_df_cleaned = result_df.drop_duplicates(keep = 'first')
        df = result_df_cleaned.reset_index(drop = True)
        # Преобразуем столбцы 'Дата' и 'Дата из СМИ' в формат datetime
        df['Дата'] = pd.to_datetime(df['Дата'])
        df['Дата из СМИ'] = pd.to_datetime(df['Дата из СМИ'])


        # Группируем по 'Канал', 'Месяц' и объединяем комментарии
        if flag_by_days:
            df_result = df[
                        (df['Дата'] - df['Дата из СМИ']).abs() < timedelta(days = 3)
                        ].groupby(['Канал', 'Месяц', 'Дата', 'Дата осуществления']).apply(SMI_info.combine_comments_by_days).reset_index(drop = True)
            
            
        else:
            df_result = df[
                        (df['Дата'] - df['Дата из СМИ']).abs() < timedelta(days = 3)
                        ].groupby(['Канал', 'Месяц', 'Дата']).apply(SMI_info.combine_comments_by_periods).reset_index(drop = True)

        #Приведение чисел в стобце Комментарий к целочисленному виду
        comments_old = list(df_result['Комментарий'])
        updated_comments = [SMI_info.replace_numbers(comment) for comment in comments_old]
        
        # Замена столбца дат на новый конвертированный столбец
        df_result['Комментарий'] = df_result['Комментарий'].replace(comments_old, updated_comments)
        df_result_cleaned = df_result.drop_duplicates(subset = ['Канал', 'Месяц', 'Комментарий'], keep = 'first')

        #Объединение комментариев, если тексты одинаковые
        text_init = list(df_result_cleaned['Комментарий'])

        # Применяем функцию к нашему списку
        df_result_cleaned = SMI_info.merge_identical_rows(df_result_cleaned)

        if flag_by_days:
            # Определяем уникальные каналы через группировку
            is_unique = df_result_cleaned.groupby('Канал')['Канал'].transform('count') == 1

            # Применяем фильтр
            df_result_cleaned_ = df_result_cleaned.loc[is_unique | (df_result_cleaned['Дата осуществления'] == True)]
            return df_result_cleaned_
        else:
            return df_result_cleaned