"""
Main script for COMTRADE file processing.

This script demonstrates how to use ComtradeReader and ComtradeDatabaseWriter
to read COMTRADE oscillogram files and store the data in a SQLite database.
"""

import os
from pathlib import Path
from comtrade_reader import ComtradeReader
from comtrade_db_writer import ComtradeDatabaseWriter


def process_comtrade_file(cfg_path: str, db_path: str, table_name: str = None):
    """
    Process a single COMTRADE file and store it in the database.
    
    Args:
        cfg_path: Path to the .cfg file
        db_path: Path to the SQLite database
        table_name: Optional table name (defaults to file stem)
    """
    print(f"\n{'='*60}")
    print(f"Processing: {cfg_path}")
    print('='*60)
    
    # Create reader instance
    reader = ComtradeReader(cfg_path)
    
    # Read CFG file
    print("\n1. Reading CFG file...")
    cfg_data = reader.read_cfg()
    
    print(f"   Version: {cfg_data.get('version', 'N/A')}")
    print(f"   Standard version: {cfg_data.get('standard_version', 'N/A')}")
    print(f"   Total channels: {cfg_data.get('total_channels', 0)}")
    print(f"   Analog channels: {cfg_data.get('analog_channels', 0)}")
    print(f"   Digital channels: {cfg_data.get('digital_channels', 0)}")
    print(f"   Frequency: {cfg_data.get('frequency', 0)} Hz")
    print(f"   Sample rate: {cfg_data.get('sample_rate', 0)} Hz")
    print(f"   Number of rates: {cfg_data.get('num_rates', 0)}")
    print(f"   Number of samples: {cfg_data.get('num_samples', 0)}")
    print(f"   Start time: {cfg_data.get('start_time', 'N/A')}")
    print(f"   Data format: {cfg_data.get('data_format', 'N/A')}")
    
    # Print channel information
    print("\n   Channels:")
    for ch in cfg_data.get('channels', []):
        units = ch.get('units', '')
        multiplier = ch.get('multiplier', 1.0)
        offset = ch.get('offset', 0.0)
        ch_type = 'A' if ch.get('is_analog', True) else 'D'
        print(f"      [{ch_type}] {ch['name']} (units: {units}, multiplier: {multiplier}, offset: {offset})")
    
    # Read DAT file
    print("\n2. Reading DAT file...")
    dat_data = reader.read_dat()
    
    print(f"   Samples read: {len(dat_data.get('scaled_data', []))}")
    print(f"   Columns: {dat_data.get('column_names', [])}")
    
    # Show first few samples
    print("\n   First 3 samples (scaled values):")
    scaled_data = dat_data.get('scaled_data', [])
    sample_numbers = dat_data.get('header', {}).get('sample_numbers', [])
    for i in range(min(3, len(scaled_data))):
        print(f"      Sample {sample_numbers[i]}: {scaled_data[i][:3]}...")  # Show first 3 channels
    
    # Write to database
    print(f"\n3. Writing to database: {db_path}")
    
    # Use file stem as table name if not provided
    if table_name is None:
        table_name = Path(cfg_path).stem
    
    writer = ComtradeDatabaseWriter(db_path)
    
    try:
        # Create table with column names including units
        print(f"   Creating table: {table_name}")
        create_sql = writer.create_table_for_comtrade(table_name, cfg_data)
        print(f"   Table created successfully")
        
        # Write data
        print(f"   Writing data...")
        rows_inserted = writer.write_comtrade_data(table_name, dat_data, cfg_data)
        print(f"   Rows inserted: {rows_inserted}")
        
        # Write metadata
        print(f"   Writing metadata...")
        metadata_id = writer.write_comtrade_metadata(
            'comtrade_metadata', 
            cfg_data, 
            dat_data.get('metadata', {})
        )
        print(f"   Metadata record ID: {metadata_id}")
        
        # Show table info
        print(f"\n   Table structure:")
        table_info = writer.get_table_info(table_name)
        for col in table_info:
            print(f"      {col['name']} ({col['type']})")
        
    finally:
        writer.close()
    
    print(f"\n✓ Successfully processed {Path(cfg_path).name}")
    return cfg_data, dat_data


if __name__ == '__main__':
    # Путь к осциллограмме (без расширения) - задаётся в коде
    base_path = "/workspace/oscillograms_9/TestSignals1"
    
    cfg_file = f"{base_path}.cfg"
    dat_file = f"{base_path}.dat"
    db_file = f"{base_path}.db"

    print(f"Обработка осциллограммы: {base_path}")
    print("-" * 50)

    # Чтение данных
    reader = ComtradeReader(cfg_file)
    
    print("Чтение CFG файла...")
    cfg_data = reader.read_cfg()
    print(f"Частота сети: {cfg_data.get('frequency')} Гц")
    print(f"Частота дискретизации: {cfg_data.get('sample_rate')} Гц")
    print(f"Количество выборок: {cfg_data.get('num_samples')}")
    print(f"Количество аналоговых каналов: {cfg_data.get('analog_channels', 0)}")
    print(f"Количество цифровых каналов: {cfg_data.get('digital_channels', 0)}")

    print("\nЧтение DAT файла...")
    dat_data = reader.read_dat()
    print(f"Прочитано строк данных: {len(dat_data.get('scaled_data', []))}")
    print(f"Каналы: {dat_data.get('column_names')}")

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
