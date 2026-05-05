from comtrade_reader import ComtradeReader
from comtrade_db_writer import ComtradeDatabaseWriter


# Путь к осциллограмме (без расширения) - задаётся в коде
base_path = "oscillograms_9/TestSignals1"

cfg_file = f"{base_path}.cfg"
dat_file = f"{base_path}.dat"
db_file = f"{base_path}.db"

print(f"Обработка осциллограммы: {base_path}")
print("-" * 51)

# Чтение данных
reader = ComtradeReader(cfg_file)

print("Чтение CFG файла...")
cfg_data = reader.read_cfg
print(cfg_data)
print(f"Частота сети: {cfg_data.get('frequency')} Гц")
print(f"Частота дискретизации: {cfg_data.get('sample_rate')} Гц")
print(f"Количество выборок: {cfg_data.get('num_samples')}")
print(f"Количество аналоговых каналов: {cfg_data.get('analog_channels', 0)}")
print(f"Количество цифровых каналов: {cfg_data.get('digital_channels', 0)}")

#print(cfg_data)

print("\nЧтение DAT файла...")
dat_data = reader.read_dat()
print(f"Прочитано строк данных: {len(dat_data.get('scaled_data', []))}")
print(f"Каналы: {dat_data.get('column_names')}")

#print(dat_data)

# Запись в БД
print("\nЗапись данных в базу данных...")
db_writer = ComtradeDatabaseWriter(db_file)

table_name = "oscillogram_data"
db_writer.create_table_for_comtrade(table_name, cfg_data)
rows_written = db_writer.write_comtrade_data(table_name, dat_data, cfg_data)
print(f"Записано строк в БД: {rows_written}")

db_writer.write_comtrade_metadata('comtrade_metadata', cfg_data, dat_data.get('metadata', {}))
print("Метаданные записаны в таблицу 'comtrade_metadata'")

db_writer.close()

print("\nГотово!")
