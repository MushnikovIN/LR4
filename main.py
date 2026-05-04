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


def main():
    """Main function to demonstrate COMTRADE processing."""
    # Directory containing COMTRADE files
    oscillograms_dir = Path('/workspace/oscillograms_9')
    
    # Database path
    db_path = '/workspace/comtrade_data.db'
    
    # Remove existing database for clean test
    if os.path.exists(db_path):
        os.remove(db_path)
    
    # Find all CFG files
    cfg_files = list(oscillograms_dir.glob('*.cfg'))
    
    if not cfg_files:
        print(f"No CFG files found in {oscillograms_dir}")
        return
    
    print(f"Found {len(cfg_files)} COMTRADE file(s) to process")
    
    # Process each file
    for cfg_file in cfg_files:
        process_comtrade_file(str(cfg_file), db_path)
    
    print(f"\n{'='*60}")
    print(f"All files processed! Database saved to: {db_path}")
    print('='*60)
    
    # Verify database content
    print("\nVerifying database content...")
    writer = ComtradeDatabaseWriter(db_path)
    try:
        # List all tables
        conn = writer.connect()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        print(f"Tables in database: {[t[0] for t in tables]}")
        
        # Show metadata
        cursor.execute("SELECT record_name, frequency, sample_rate, num_samples FROM comtrade_metadata")
        metadata_rows = cursor.fetchall()
        print(f"\nMetadata records:")
        for row in metadata_rows:
            print(f"   {row[0]}: freq={row[1]}Hz, rate={row[2]}Hz, samples={row[3]}")
        
        # Show sample data from first table
        if len(cfg_files) > 0:
            first_table = Path(cfg_files[0]).stem
            cursor.execute(f"SELECT * FROM \"{first_table}\" LIMIT 3")
            data_rows = cursor.fetchall()
            print(f"\nSample data from '{first_table}' (first 3 rows):")
            for row in data_rows:
                print(f"   {row[:5]}...")  # Show first 5 columns
    finally:
        writer.close()


if __name__ == '__main__':
    main()
