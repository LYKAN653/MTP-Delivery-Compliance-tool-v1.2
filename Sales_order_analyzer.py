import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import re
import math
from fuzzywuzzy import fuzz
import warnings
import tkinter as tk
from tkinter import filedialog, messagebox
warnings.filterwarnings('ignore')

# Version: 2.0 with MSQ logic and lead time parsing fix
print("Sales Order Analyzer v2.0 loading...")

class SalesOrderAnalyzer:
    """
    Analyzes sales order data with lead times and dispatch status
    """
    
    def __init__(self):
        self.df_orders = None
        self.df_lead_times = None
        self.df_locations = None
        
    def extract_timestamp(self, text):
        """
        Extract timestamp from remark text
        Format: "DD MMM YYYY HH:MM:SS (remark)"
        Returns datetime object or None
        """
        if pd.isna(text) or text == '':
            return None
        
        # Pattern to match date format like "07 Mar 2026 18:49:52"
        pattern = r'(\d{2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2})'
        matches = re.findall(pattern, str(text))
        
        if matches:
            try:
                # Return the first timestamp found
                return datetime.strptime(matches[0], '%d %b %Y %H:%M:%S')
            except:
                return None
        return None
    
    def extract_all_timestamps(self, text):
        """
        Extract all timestamps from a remark field
        Format: "DD MMM YYYY HH:MM:SS (remark)"
        Returns list of datetime objects
        """
        if pd.isna(text) or text == '':
            return []
        
        # Pattern to match date format like "07 Mar 2026 18:49:52"
        pattern = r'(\d{2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2})'
        matches = re.findall(pattern, str(text))
        
        timestamps = []
        for match in matches:
            try:
                ts = datetime.strptime(match, '%d %b %Y %H:%M:%S')
                timestamps.append(ts)
            except:
                pass
        
        return sorted(timestamps)  # Return sorted chronologically
    
    def extract_scheduled_dispatch_date(self, text):
        """
        Extract scheduled dispatch date from PPC remarks
        Format: "Dispatch plan : DD/MM/YY"
        Returns datetime object or None
        """
        if pd.isna(text) or text == '':
            return None
        
        # Pattern to match "Dispatch plan : DD/MM/YY" or "DD/MM/YY"
        pattern = r'dispatch\s+plan\s*:\s*(\d{1,2})/(\d{1,2})/(\d{2,4})'
        matches = re.findall(pattern, str(text), re.IGNORECASE)
        
        if matches:
            try:
                # Take the last dispatch plan date (most recent)
                day, month, year = matches[-1]
                # Handle 2-digit year
                year = int(year)
                if year < 100:
                    year = 2000 + year if year < 50 else 1900 + year
                
                return datetime(year, int(month), int(day))
            except:
                return None
        return None
    
    def extract_all_remarks_timestamps(self, row):
        """
        Extract all timestamps from all remark columns and arrange chronologically.
        Returns: list of tuples [(timestamp, remark_column, remark_text), ...]
        """
        all_timestamps = []
        remark_columns = ['Cost Approval Remark', 'Account Remark', 'PPC Remark', 'Dispatch Remark']
        
        for remark_col in remark_columns:
            remark_text = row.get(remark_col, '')
            if pd.isna(remark_text) or remark_text == '':
                continue
            
            # Extract all timestamps from this remark
            pattern = r'(\d{2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2})'
            matches = re.findall(pattern, str(remark_text))
            
            for match in matches:
                try:
                    ts = datetime.strptime(match, '%d %b %Y %H:%M:%S')
                    all_timestamps.append((ts, remark_col, remark_text[:100]))
                except:
                    continue
        
        # Sort by timestamp (ascending order)
        all_timestamps.sort(key=lambda x: x[0])
        return all_timestamps
    
    def identify_bottleneck_stage_v2(self, row):
        """
        Identify bottleneck stage based on largest consecutive timestamp gap.
        Returns the remark column where the largest gap ends.
        """
        details = self.get_bottleneck_gap_details(row)
        return details.get('Bottleneck_Stage')

    def get_bottleneck_gap_details(self, row):
        """
        Analyze all remark timestamps for an order, identify the largest gap,
        and classify the bottleneck stage and department.
        """
        all_timestamps = self.extract_all_remarks_timestamps(row)
        if len(all_timestamps) < 2:
            return {
                'Bottleneck_Gap_Start_Stage': None,
                'Bottleneck_Gap_End_Stage': None,
                'Bottleneck_Gap_Start_TS': None,
                'Bottleneck_Gap_End_TS': None,
                'Bottleneck_Gap_Days': None,
                'Bottleneck_Stage': None,
                'Bottleneck_Department': None,
                'Bottleneck_Detail': None,
                'Bottleneck_Scheduled': False,
                'Bottleneck_Scheduled_Lag_Days': None
            }

        stage_mapping = {
            'Cost Approval Remark': 'Cost Approval',
            'Account Remark': 'Account Approval',
            'PPC Remark': 'PPC',
            'Dispatch Remark': 'Dispatch'
        }

        max_gap = 0
        gap_start = gap_end = None
        gap_start_stage = gap_end_stage = None
        gap_start_text = gap_end_text = None

        for i in range(len(all_timestamps) - 1):
            current = all_timestamps[i]
            next_item = all_timestamps[i + 1]
            gap_days = (next_item[0] - current[0]).total_seconds() / (3600 * 24)
            if gap_days > max_gap:
                max_gap = gap_days
                gap_start = current[0]
                gap_end = next_item[0]
                gap_start_stage = stage_mapping.get(current[1], current[1])
                gap_end_stage = stage_mapping.get(next_item[1], next_item[1])
                gap_start_text = current[2]
                gap_end_text = next_item[2]

        bottleneck_stage = gap_end_stage
        bottleneck_department = None
        special_label = None
        bottleneck_detail = f"Gap between {gap_start_stage} and {gap_end_stage}"
        bottleneck_scheduled = False
        scheduled_lag = None

        ppc_remark = str(row.get('PPC Remark', '')).lower()
        scheduling_keywords = ['schedule', 'batch', 'dispatch plan', 'dispatch batch', 'scheduled']
        has_scheduling_keyword = any(keyword in ppc_remark for keyword in scheduling_keywords)
        schedule_date = row.get('Scheduled_Dispatch_Date')
        ppc_reference_ts = None
        if pd.notna(row.get('PPC_Last_Timestamp')):
            ppc_reference_ts = row.get('PPC_Last_Timestamp')
        elif pd.notna(row.get('PPC_First_Timestamp')):
            ppc_reference_ts = row.get('PPC_First_Timestamp')
        elif len(row.get('PPC_Timestamps', [])) > 0:
            ppc_reference_ts = row['PPC_Timestamps'][0]

        if has_scheduling_keyword and pd.notna(schedule_date) and ppc_reference_ts is not None:
            if schedule_date.date() > ppc_reference_ts.date():
                bottleneck_scheduled = True
                scheduled_lag = (schedule_date.date() - ppc_reference_ts.date()).days
                special_label = 'Scheduled Dispatch'
            elif schedule_date.date() == ppc_reference_ts.date():
                bottleneck_scheduled = False
            else:
                bottleneck_scheduled = False

        material_ready = 'material is ready' in ppc_remark or 'ready for dispatch' in ppc_remark
        if material_ready and gap_start_stage == 'PPC':
            special_label = 'Hold or Dispatch'

        if special_label == 'Hold or Dispatch':
            bottleneck_stage = 'Hold or Dispatch'
            bottleneck_department = 'Hold or Dispatch'
        elif special_label == 'Scheduled Dispatch':
            bottleneck_stage = 'Scheduled Dispatch'
            bottleneck_department = 'Scheduled Dispatch'
        else:
            if bottleneck_stage == 'Account Approval':
                bottleneck_department = 'Account Approval'
            elif bottleneck_stage == 'Cost Approval':
                bottleneck_department = 'Cost Approval'
            elif bottleneck_stage == 'Dispatch':
                bottleneck_department = 'Dispatch'
            elif bottleneck_stage == 'PPC':
                if gap_start_stage == 'Account Approval':
                    bottleneck_department = 'PPC Planning'
                else:
                    bottleneck_department = 'PPC Production'
            else:
                bottleneck_department = bottleneck_stage

        return {
            'Bottleneck_Gap_Start_Stage': gap_start_stage,
            'Bottleneck_Gap_End_Stage': gap_end_stage,
            'Bottleneck_Gap_Start_TS': gap_start,
            'Bottleneck_Gap_End_TS': gap_end,
            'Bottleneck_Gap_Days': round(max_gap, 2) if max_gap > 0 else None,
            'Bottleneck_Stage': bottleneck_stage,
            'Bottleneck_Department': bottleneck_department,
            'Bottleneck_Detail': bottleneck_detail,
            'Bottleneck_Scheduled': bottleneck_scheduled,
            'Bottleneck_Scheduled_Lag_Days': scheduled_lag
        }
    
    def get_max_gap_between_remarks(self, row):
        """
        Get the maximum gap (in days) between consecutive timestamps across all remarks.
        """
        all_timestamps = self.extract_all_remarks_timestamps(row)
        
        if len(all_timestamps) < 2:
            return None
        
        max_gap = 0
        for i in range(len(all_timestamps) - 1):
            gap_days = (all_timestamps[i + 1][0] - all_timestamps[i][0]).total_seconds() / (3600 * 24)
            max_gap = max(max_gap, gap_days)
        
        return round(max_gap, 2) if max_gap > 0 else None
        """
        Extract all timestamps from text (for PPC remarks with multiple entries)
        Returns list of datetime objects
        """
        if pd.isna(text) or text == '':
            return []
        
        pattern = r'(\d{2}\s+\w{3}\s+\d{4}\s+\d{2}:\d{2}:\d{2})'
        matches = re.findall(pattern, str(text))
        
        timestamps = []
        for match in matches:
            try:
                timestamps.append(datetime.strptime(match, '%d %b %Y %H:%M:%S'))
            except:
                continue
        
        return sorted(timestamps)
    
    def fuzzy_match_item(self, item_desc, reference_items, threshold=60):
        """
        Perform fuzzy matching for item description
        Returns best match, lead time, and item group
        """
        if pd.isna(item_desc):
            return None, None, None
        
        best_match = None
        best_score = 0
        best_lead_time = None
        best_item_group = None
        
        for idx, ref_item in reference_items.iterrows():
            score = fuzz.ratio(str(item_desc).lower(), 
                             str(ref_item.get('Item Description', '')).lower())
            
            if score > best_score and score >= threshold:
                best_score = score
                best_match = ref_item.get('Item Description')
                best_lead_time = ref_item.get('Lead Time')
                best_item_group = ref_item.get('Item Group')
                if pd.isna(best_item_group) or best_item_group == '':
                    best_item_group = ref_item.get('Item Category')
                if pd.isna(best_item_group) or best_item_group == '':
                    best_item_group = ref_item.get('Item Categories')
        
        return best_match, best_lead_time, best_item_group
    
    def load_data(self, orders_file1, orders_file2, lead_times_file, locations_file=None):
        """
        Load all data files
        """
        print("Loading data files...")
        
        # Load sales order data from both files if available
        df1 = pd.read_excel(orders_file1)
        if orders_file2 and str(orders_file2).strip() != '':
            df2 = pd.read_excel(orders_file2)
            self.df_orders = pd.concat([df1, df2], ignore_index=True)
        else:
            self.df_orders = df1.copy()
        
        # Load lead times from all relevant sheets
        try:
            excel_file = pd.ExcelFile(lead_times_file)
            sheets_to_load = ['CONCEPT ', 'MPPL', 'Lashing', 'Sheet1', 'Sheet2']
            lead_time_frames = []

            for sheet_name in sheets_to_load:
                if sheet_name not in excel_file.sheet_names:
                    continue

                df_sheet = pd.read_excel(excel_file, sheet_name=sheet_name)
                df_sheet['Lead_Time_Source'] = sheet_name

                # Normalize tag lookup columns
                if 'Tag No' in df_sheet.columns and 'Item Number' not in df_sheet.columns:
                    df_sheet['Item Number'] = df_sheet['Tag No']

                if sheet_name == 'MPPL' and 'Lead Time' in df_sheet.columns:
                    df_sheet['Lead Time'] = pd.to_numeric(df_sheet['Lead Time'], errors='coerce') / 24.0

                if 'Lead time for production' in df_sheet.columns:
                    df_sheet['Lead Time'] = df_sheet['Lead time for production']

                if 'Lead Time.1' in df_sheet.columns and 'Lead Time' not in df_sheet.columns:
                    df_sheet['Lead Time'] = df_sheet['Lead Time.1']

                # Normalize category fields for sheets that use Item Category instead of Item Group
                if 'Item Category' in df_sheet.columns and 'Item Group' not in df_sheet.columns:
                    df_sheet['Item Group'] = df_sheet['Item Category']


                lead_time_frames.append(df_sheet)

            if lead_time_frames:
                self.df_lead_times = pd.concat(lead_time_frames, ignore_index=True)
            else:
                raise ValueError('No lead time sheets found')
            
        except Exception as e:
            print(f"Error loading lead times: {e}")
            # Fallback to loading without sheet specification (old behavior)
            self.df_lead_times = pd.read_excel(lead_times_file)
            self.df_lead_times['Lead_Time_Source'] = 'unknown'
        
        print(f"Loaded {len(self.df_orders)} order records")
        print(f"Loaded {len(self.df_lead_times)} lead time records")
        print(f"Lead time sources: {self.df_lead_times['Lead_Time_Source'].value_counts().to_dict()}")
        
        # Load locations file
        if locations_file and str(locations_file).strip() != '':
            try:
                self.df_locations = pd.read_excel(locations_file)
                print(f"Loaded {len(self.df_locations)} location records")
            except Exception as e:
                print(f"Error loading locations file '{locations_file}': {e}")
                self.df_locations = pd.DataFrame()
        else:
            try:
                self.df_locations = pd.read_excel('Location file.xlsx')
                print(f"Loaded {len(self.df_locations)} location records")
            except Exception as e:
                print(f"Error loading locations file: {e}")
                self.df_locations = pd.DataFrame()  # Empty dataframe if file not found
    
    def parse_lead_time(self, lead_time_str):
        """
        Parse lead time string which might be in formats like:
        - "5" (numeric)
        - "2 to 3 days" or "2 To 3 days" (range, case-insensitive)
        - "5 days" (with unit)
        Returns the numeric value (for ranges, takes the first number)
        """
        if pd.isna(lead_time_str) or lead_time_str == '':
            return None
        
        # Convert to string and extract numbers
        lead_time_str = str(lead_time_str).strip()
        
        # Extract first number from the string using regex
        numbers = re.findall(r'\d+\.?\d*', lead_time_str)
        
        if numbers:
            return float(numbers[0])
        
        return None
    
    def calculate_msq_based_lead_time(self, item_data, order_quantity):
        """
        Calculate lead time based on MSQ (Minimum Stock Quantity) logic:
        1. If MSQ is not defined, return the base lead time
        2. If order quantity <= MSQ: lead time is 1 day (stock available)
        3. If order quantity > MSQ:
           - Check batch quantity
           - If batch quantity is less than order quantity:
             - Calculate number of batches required (ceiling)
             - Lead time = number_of_batches * base_lead_time
           - Otherwise: use base_lead_time
        
        Args:
            item_data: row from lead times dataframe
            order_quantity: quantity from order
        
        Returns:
            Calculated lead time in days
        """
        # Get base lead time
        base_lead_time = self.parse_lead_time(item_data.get('Lead Time'))
        if base_lead_time is None:
            base_lead_time = 2  # Default for standard items
        
        # Check if MSQ is defined
        msq = item_data.get('Confirmed MSQ if any')
        if pd.isna(msq) or msq == '' or msq == 0:
            # No MSQ defined, return base lead time
            return base_lead_time
        
        try:
            msq = float(msq)
        except (ValueError, TypeError):
            # Cannot convert MSQ, return base lead time
            return base_lead_time
        
        if msq == 0:
            return base_lead_time
        
        try:
            order_qty = float(order_quantity) if pd.notna(order_quantity) else 0
        except (ValueError, TypeError):
            return base_lead_time
        
        # If order quantity is less than or equal to MSQ, lead time is 1 day (stock available)
        if order_qty <= msq:
            return 1
        
        # Order quantity >= MSQ, check batch quantity
        batch_qty = item_data.get('Batch production quantity per day')
        if pd.isna(batch_qty) or batch_qty == '' or batch_qty == 0:
            # No batch quantity defined, use base lead time
            return base_lead_time
        
        try:
            batch_qty = float(batch_qty)
        except (ValueError, TypeError):
            # Cannot convert batch qty, return base lead time
            return base_lead_time
        
        if batch_qty == 0:
            return base_lead_time
        
        # If batch quantity >= order quantity, use base lead time
        if batch_qty >= order_qty:
            return base_lead_time
        
        # Batch quantity < order quantity: calculate number of batches needed
        num_batches = math.ceil(order_qty / batch_qty)
        calculated_lead_time = num_batches * base_lead_time
        
        return calculated_lead_time
    
    def lookup_location(self, item_category):
        """
        Look up location for an item based on item category.
        Returns location if found, otherwise returns "Location not found"
        """
        if pd.isna(item_category) or item_category == '' or item_category == 'Category not found':
            return 'Location not found'
        location_column = None
        if 'Item Group' in self.df_locations.columns:
            location_column = 'Item Group'
        elif 'Item Category' in self.df_locations.columns:
            location_column = 'Item Category'
        elif 'Item Categories' in self.df_locations.columns:
            location_column = 'Item Categories'
        else:
            return 'Location not found'

        # Try exact match on Item Group / Item Category
        match_locations = self.df_locations[
            self.df_locations[location_column].astype(str).str.lower() == str(item_category).lower()
        ]
        
        if not match_locations.empty:
            location = match_locations.iloc[0].get('Location')
            if pd.notna(location) and location != '':
                return location
        
        return 'Location not found'
    
    def lookup_lead_time(self, row):
        """
        Look up lead time for an item from lead times data with MSQ logic:
        1. Try exact match on Item Description (PRIORITY - most specific)
        2. Try exact match on Tag No to Item Number (only if non-generic tags)
        3. Try fuzzy match on Item Description if no exact match
        4. Apply MSQ-based calculation if MSQ data is available
        5. If no match found, return "Lead time not found"
        """
        tag_no = row.get('Tag No')
        item_desc = row['Item Description']
        order_qty = row.get('Qty')
        
        # Try exact match on Item Description FIRST (highest priority)
        match_lead_times = self.df_lead_times[
            self.df_lead_times['Item Description'].str.lower() == str(item_desc).lower()
        ]
        
        if not match_lead_times.empty:
            item_data = match_lead_times.iloc[0]
            
            # Try MSQ-based calculation if order quantity is available
            if pd.notna(order_qty):
                lead_time = self.calculate_msq_based_lead_time(item_data, order_qty)
                if lead_time is not None:
                    return lead_time
            
            # Fallback: get base lead time
            lead_time = self.parse_lead_time(item_data.get('Lead Time'))
            if lead_time is not None:
                return lead_time
        
        # Try exact match on Tag No to Item Number (only if tag is specific, not generic like 'cust.')
        if pd.notna(tag_no) and str(tag_no).lower() not in ['cust.', 'cust', 'custom', 'n/a', 'na', 'unknown']:
            match_lead_times = self.df_lead_times[
                self.df_lead_times['Item Number'].astype(str).str.lower() == str(tag_no).lower()
            ]
            if not match_lead_times.empty:
                item_data = match_lead_times.iloc[0]
                # Try MSQ-based calculation if order quantity is available
                if pd.notna(order_qty):
                    lead_time = self.calculate_msq_based_lead_time(item_data, order_qty)
                    if lead_time is not None:
                        return lead_time
                # Fallback: get base lead time
                lead_time = self.parse_lead_time(item_data.get('Lead Time'))
                if lead_time is not None:
                    return lead_time
        
        # Try fuzzy match on Item Description
        best_match, best_lead_time, best_item_group = self.fuzzy_match_item(item_desc, self.df_lead_times)
        if best_match is not None:
            # Get the full item data for MSQ calculation
            match_lead_times = self.df_lead_times[
                self.df_lead_times['Item Description'].str.lower() == str(best_match).lower()
            ]
            if not match_lead_times.empty:
                item_data = match_lead_times.iloc[0]
                # Try MSQ-based calculation if order quantity is available
                if pd.notna(order_qty):
                    lead_time = self.calculate_msq_based_lead_time(item_data, order_qty)
                    if lead_time is not None:
                        return lead_time
                # Fallback: use fuzzy matched lead time
                return self.parse_lead_time(best_lead_time)
        
        # No match found - return indicator string
        return "Lead time not found"
    
    def lookup_item_category(self, row):
        """
        Look up item category from lead times data.
        1. Try exact match on Item Description (PRIORITY - most specific)
        2. Try exact match on Tag No to Item Number (only if non-generic tags)
        3. Try fuzzy match on Item Description if no exact match
        Returns the category (Item Group) if found, otherwise returns "Category not found"
        """
        tag_no = row.get('Tag No')
        item_desc = row['Item Description']
        
        # Try exact match on Item Description FIRST (highest priority)
        match_lead_times = self.df_lead_times[
            self.df_lead_times['Item Description'].str.lower() == str(item_desc).lower()
        ]
        
        if not match_lead_times.empty:
            row_category = match_lead_times.iloc[0].get('Item Group')
            if pd.isna(row_category) or row_category == '':
                row_category = match_lead_times.iloc[0].get('Item Category')
            if pd.isna(row_category) or row_category == '':
                row_category = match_lead_times.iloc[0].get('Item Categories')
            category = row_category
            if pd.notna(category) and category != '':
                return category
        
        # Try exact match on Tag No to Item Number (only if tag is specific, not generic)
        if pd.notna(tag_no) and str(tag_no).lower() not in ['cust.', 'cust', 'custom', 'n/a', 'na', 'unknown']:
            match_lead_times = self.df_lead_times[
                self.df_lead_times['Item Number'].astype(str).str.lower() == str(tag_no).lower()
            ]
            if not match_lead_times.empty:
                row_category = match_lead_times.iloc[0].get('Item Group')
                if pd.isna(row_category) or row_category == '':
                    row_category = match_lead_times.iloc[0].get('Item Category')
                if pd.isna(row_category) or row_category == '':
                    row_category = match_lead_times.iloc[0].get('Item Categories')
                category = row_category
                if pd.notna(category) and category != '':
                    return category
        
        # Try fuzzy match on Item Description
        best_match, _, best_item_group = self.fuzzy_match_item(item_desc, self.df_lead_times)
        if best_match is not None and best_item_group is not None:
            return best_item_group
        
        return "Category not found"
    
    def calculate_time_differences(self):
        """
        Calculate all required timestamp differences
        """
        print("Calculating timestamp differences...")
        
        # Parse OA Date - format is "DD MMM YYYY HH:MM:SS:milliseconds"
        def parse_oa_date(date_str):
            if pd.isna(date_str):
                return None
            try:
                # Remove milliseconds if present
                date_str = str(date_str).rsplit(':', 1)[0]  # Remove last :000
                return datetime.strptime(date_str, '%d %b %Y %H:%M:%S')
            except:
                return None
        
        self.df_orders['OA_Date_Parsed'] = self.df_orders['OA Date'].apply(parse_oa_date)
        
        # Add lead time column
        print("Looking up lead times...")
        self.df_orders['Lead_Time_Days'] = self.df_orders.apply(
            self.lookup_lead_time, axis=1
        )
        
        # Add item category column
        print("Looking up item categories...")
        self.df_orders['Item_Category'] = self.df_orders.apply(
            self.lookup_item_category, axis=1
        )
        
        # Add location lookup column based on Item Category
        print("Looking up item locations...")
        self.df_orders['Item_Location'] = self.df_orders['Item_Category'].apply(
            self.lookup_location
        )
        
        # Calculate ideal dispatch date (only for numeric lead times)
        def calc_ideal_dispatch(row):
            if pd.notna(row['OA_Date_Parsed']) and isinstance(row['Lead_Time_Days'], (int, float)):
                try:
                    return row['OA_Date_Parsed'] + timedelta(days=float(row['Lead_Time_Days']))
                except:
                    return None
            return None
        
        self.df_orders['Ideal_Dispatch_Date'] = self.df_orders.apply(
            calc_ideal_dispatch, axis=1
        )
        
        # Extract all Account Approval timestamps (similar to PPC)
        self.df_orders['Account_Timestamps'] = self.df_orders['Account Remark'].apply(
            self.extract_all_timestamps
        )
        
        # Calculate maximum difference between consecutive Account timestamps
        def calc_max_account_diff(timestamps):
            if len(timestamps) < 2:
                return None, None, None  # max_diff, start_ts, end_ts
            
            max_diff = 0
            max_diff_start = None
            max_diff_end = None
            
            for i in range(len(timestamps) - 1):
                diff = (timestamps[i + 1] - timestamps[i]).total_seconds() / (3600 * 24)
                if diff > max_diff:
                    max_diff = diff
                    max_diff_start = timestamps[i]
                    max_diff_end = timestamps[i + 1]
            
            return round(max_diff, 2) if max_diff > 0 else None, max_diff_start, max_diff_end
        
        self.df_orders[['Max_Account_Diff_Days', 'Max_Account_Diff_Start_TS', 'Max_Account_Diff_End_TS']] = self.df_orders['Account_Timestamps'].apply(
            lambda x: pd.Series(calc_max_account_diff(x))
        )
        
        # Extract timestamps from remark columns
        print("Parsing remark timestamps...")
        self.df_orders['Cost_Approval_Timestamp'] = self.df_orders['Cost Approval Remark'].apply(
            self.extract_timestamp
        )
        self.df_orders['Account_Remark_Timestamp'] = self.df_orders['Account_Timestamps'].apply(
            lambda x: x[0] if len(x) > 0 else None
        )
        self.df_orders['Dispatch_Remark_Timestamp'] = self.df_orders['Dispatch Remark'].apply(
            self.extract_timestamp
        )
        
        # Extract all PPC timestamps
        self.df_orders['PPC_Timestamps'] = self.df_orders['PPC Remark'].apply(
            self.extract_all_timestamps
        )
        
        # Extract scheduled dispatch date from PPC remarks
        self.df_orders['Scheduled_Dispatch_Date'] = self.df_orders['PPC Remark'].apply(
            self.extract_scheduled_dispatch_date
        )
        
        # Calculate differences
        print("Calculating time differences...")
        
        # a. OA Date to Ideal Dispatch Date
        self.df_orders['Diff_OA_to_Ideal_Dispatch'] = self.df_orders.apply(
            lambda row: (row['Ideal_Dispatch_Date'] - row['OA_Date_Parsed']).days 
            if pd.notna(row['Ideal_Dispatch_Date']) and pd.notna(row['OA_Date_Parsed']) 
            else None,
            axis=1
        )
        
        # b. OA Date to Cost Approval (only if Cost Approval Remark exists)
        self.df_orders['Diff_OA_to_Cost_Approval'] = self.df_orders.apply(
            lambda row: round((row['Cost_Approval_Timestamp'] - row['OA_Date_Parsed']).total_seconds() / (3600 * 24), 2)
            if pd.notna(row['Cost_Approval_Timestamp']) and pd.notna(row['OA_Date_Parsed']) and pd.notna(row['Cost Approval Remark'])
            else None,
            axis=1
        )
        
        # c. OA Date to Account Remark
        self.df_orders['Diff_OA_to_Account'] = self.df_orders.apply(
            lambda row: round((row['Account_Remark_Timestamp'] - row['OA_Date_Parsed']).total_seconds() / (3600 * 24), 2)
            if pd.notna(row['Account_Remark_Timestamp']) and pd.notna(row['OA_Date_Parsed']) 
            else None,
            axis=1
        )
        
        # d. Cost Approval to Account Remark
        self.df_orders['Diff_Cost_to_Account'] = self.df_orders.apply(
            lambda row: round((row['Account_Remark_Timestamp'] - row['Cost_Approval_Timestamp']).total_seconds() / (3600 * 24), 2)
            if pd.notna(row['Account_Remark_Timestamp']) and pd.notna(row['Cost_Approval_Timestamp']) 
            else None,
            axis=1
        )
        
        # e. Account Remark to First PPC Remark
        self.df_orders['Diff_Account_to_PPC_First'] = self.df_orders.apply(
            lambda row: round((row['PPC_Timestamps'][0] - row['Account_Remark_Timestamp']).total_seconds() / (3600 * 24), 2)
            if len(row['PPC_Timestamps']) > 0 and pd.notna(row['Account_Remark_Timestamp']) 
            else None,
            axis=1
        )
        
        # f. PPC Timestamps differences (dynamic columns)
        max_ppc_timestamps = self.df_orders['PPC_Timestamps'].apply(len).max()
        
        for i in range(max_ppc_timestamps):
            self.df_orders[f'PPC_Timestamp_{i+1}'] = self.df_orders['PPC_Timestamps'].apply(
                lambda x: x[i] if len(x) > i else None
            )
        
        for i in range(max_ppc_timestamps - 1):
            self.df_orders[f'Diff_PPC_{i+1}_to_PPC_{i+2}'] = self.df_orders.apply(
                lambda row: round((row[f'PPC_Timestamp_{i+2}'] - row[f'PPC_Timestamp_{i+1}']).total_seconds() / (3600 * 24), 2)
                if pd.notna(row[f'PPC_Timestamp_{i+2}']) and pd.notna(row[f'PPC_Timestamp_{i+1}']) 
                else None,
                axis=1
            )
        
        # g. Last PPC Timestamp to Dispatch Remark
        self.df_orders['PPC_Last_Timestamp'] = self.df_orders['PPC_Timestamps'].apply(
            lambda x: x[-1] if len(x) > 0 else None
        )
        
        self.df_orders['Diff_PPC_Last_to_Dispatch'] = self.df_orders.apply(
            lambda row: round((row['Dispatch_Remark_Timestamp'] - row['PPC_Last_Timestamp']).total_seconds() / (3600 * 24), 2)
            if pd.notna(row['Dispatch_Remark_Timestamp']) and pd.notna(row['PPC_Last_Timestamp']) 
            else None,
            axis=1
        )
        
        # h. OA Date to Dispatch Remark
        self.df_orders['Diff_OA_to_Dispatch'] = self.df_orders.apply(
            lambda row: round((row['Dispatch_Remark_Timestamp'] - row['OA_Date_Parsed']).days, 2)
            if pd.notna(row['Dispatch_Remark_Timestamp']) and pd.notna(row['OA_Date_Parsed']) 
            else None,
            axis=1
        )
        
        # i. PPC First Remark to Dispatch Date
        self.df_orders['PPC_First_Timestamp'] = self.df_orders['PPC_Timestamps'].apply(
            lambda x: x[0] if len(x) > 0 else None
        )
        
        self.df_orders['Diff_PPC_First_to_Dispatch'] = self.df_orders.apply(
            lambda row: round((row['Dispatch_Remark_Timestamp'] - row['PPC_First_Timestamp']).total_seconds() / (3600 * 24), 2)
            if pd.notna(row['Dispatch_Remark_Timestamp']) and pd.notna(row['PPC_First_Timestamp']) 
            else None,
            axis=1
        )
    
    def determine_dispatch_status(self):
        """
        Determine dispatch status based on calculated lead time and identify delays
        """
        print("Determining dispatch status...")
        
        def get_status(row):
            dispatch_remark = str(row.get('Dispatch Remark', '')).lower()
            
            # Check if dispatched - look for "dispatch done" in various formats
            if 'dispatch done' in dispatch_remark or 'dispatched' in dispatch_remark:
                # Compare actual vs calculated lead time based on OA Date
                if pd.notna(row['Diff_OA_to_Dispatch']) and isinstance(row['Lead_Time_Days'], (int, float)):
                    # Dispatch is on time if actual dispatch days <= calculated lead time
                    if row['Diff_OA_to_Dispatch'] <= row['Lead_Time_Days']:
                        return 'On Time'
                    else:
                        return 'Delayed'
                return 'Dispatched'
            else:
                return 'Pending Dispatch'
        
        self.df_orders['Dispatch_Status'] = self.df_orders.apply(get_status, axis=1)
        
        # Reclassify status for Scheduled Dispatch orders
        # If bottleneck is "Scheduled Dispatch", compare actual dispatch with scheduled date
        def reclassify_scheduled_dispatch(row):
            if row['Dispatch_Status'] == 'Delayed' or row['Dispatch_Status'] == 'On Time':
                # Check if this order has a scheduled dispatch date
                if pd.notna(row.get('Scheduled_Dispatch_Date')) and pd.notna(row['Dispatch_Remark_Timestamp']):
                    # Compare actual dispatch timestamp with scheduled date
                    actual_date = row['Dispatch_Remark_Timestamp'].date() if hasattr(row['Dispatch_Remark_Timestamp'], 'date') else row['Dispatch_Remark_Timestamp']
                    scheduled_date = row['Scheduled_Dispatch_Date'].date() if hasattr(row['Scheduled_Dispatch_Date'], 'date') else row['Scheduled_Dispatch_Date']
                    
                    if actual_date <= scheduled_date:
                        return 'On Time'
                    else:
                        return 'Delayed'
            
            return row['Dispatch_Status']
        
        self.df_orders['Dispatch_Status'] = self.df_orders.apply(reclassify_scheduled_dispatch, axis=1)
        
        # Calculate "Delayed by" days (difference between actual and calculated lead time)
        def calc_delayed_by(row):
            if row['Dispatch_Status'] != 'Delayed':
                return None
            
            if pd.notna(row['Diff_OA_to_Dispatch']) and isinstance(row['Lead_Time_Days'], (int, float)):
                return row['Diff_OA_to_Dispatch'] - row['Lead_Time_Days']
            
            return None
        
        self.df_orders['Delayed_By_Days'] = self.df_orders.apply(calc_delayed_by, axis=1)
        
        # Identify bottleneck stage using new comprehensive logic
        print("Identifying bottleneck stages...")
        # Compute bottleneck gap details for every order and keep results for both delayed and on-time orders
        print("Computing bottleneck gap details...")
        gap_details_df = self.df_orders.apply(
            self.get_bottleneck_gap_details, axis=1, result_type='expand'
        )
        self.df_orders = pd.concat([self.df_orders, gap_details_df], axis=1)

        # If Bottleneck_Stage is not set from the gap details, fallback to previous logic
        self.df_orders['Bottleneck_Stage'] = self.df_orders['Bottleneck_Stage'].fillna(
            self.df_orders.apply(self.identify_bottleneck_stage_v2, axis=1)
        )

        # Get maximum gap between any consecutive remarks
        self.df_orders['Max_Gap_Between_Remarks_Days'] = self.df_orders.apply(
            self.get_max_gap_between_remarks, axis=1
        )
        
        # Identify bottleneck for delayed orders with duration
        def identify_bottleneck(row):
            if row['Dispatch_Status'] != 'Delayed':
                return None
            
            time_diffs = {}
            
            # Only consider Cost Approval if remark exists
            if pd.notna(row['Cost Approval Remark']):
                time_diffs['Cost Approval'] = row.get('Diff_OA_to_Cost_Approval', 0) or 0
            
            time_diffs['Account Approval'] = row.get('Diff_Cost_to_Account', 0) or 0
            time_diffs['PPC Planning'] = row.get('Diff_Account_to_PPC_First', 0) or 0
            time_diffs['PPC Production'] = row.get('Diff_PPC_Last_to_Dispatch', 0) or 0
            
            if all(v == 0 for v in time_diffs.values()):
                return None
            
            bottleneck = max(time_diffs, key=time_diffs.get)
            
            # Use gap-based stage if available
            if pd.notna(row.get('Bottleneck_Department')):
                return row['Bottleneck_Department']
            
            # Check if it's PPC Production and material is ready for dispatch
            if bottleneck == 'PPC Production':
                ppc_remark = str(row.get('PPC Remark', '')).lower()
                if 'material is ready' in ppc_remark or 'ready for dispatch' in ppc_remark:
                    return 'Hold or Dispatch'
            
            # Check if it's PPC Production or Account Approval and dispatch is scheduled
            if bottleneck in ['PPC Production', 'Account Approval', 'PPC Planning']:
                ppc_remark = str(row.get('PPC Remark', '')).lower()
                scheduling_keywords = ['schedule', 'dispatch plan', 'batch', 'dispatch batch', 'scheduled']
                if any(keyword in ppc_remark for keyword in scheduling_keywords):
                    return 'Scheduled Dispatch'
            
            return bottleneck
        
        self.df_orders['Bottleneck_Department'] = self.df_orders.apply(
            identify_bottleneck, axis=1
        )
        
        # Calculate duration in bottleneck department
        def get_bottleneck_duration(row):
            if row['Dispatch_Status'] != 'Delayed' or pd.isna(row['Bottleneck_Department']):
                return None
            
            bottleneck = row['Bottleneck_Department']
            
            if bottleneck == 'Cost Approval':
                duration = row.get('Diff_OA_to_Cost_Approval', None)
            elif bottleneck == 'Account Approval':
                duration = row.get('Diff_Cost_to_Account', None)
            elif bottleneck == 'PPC Planning':
                duration = row.get('Diff_Account_to_PPC_First', None)
            elif bottleneck == 'PPC Production' or bottleneck == 'Hold or Dispatch' or bottleneck == 'Scheduled Dispatch':
                duration = row.get('Diff_PPC_Last_to_Dispatch', None)
            else:
                duration = None
            
            return duration
        
        self.df_orders['Bottleneck_Duration_Hours'] = self.df_orders.apply(
            get_bottleneck_duration, axis=1
        )
        
        # Determine delay reason
        def get_delay_reason(row):
            if row['Dispatch_Status'] != 'Delayed':
                return None
            
            ppc_remark = str(row.get('PPC Remark', '')).lower()
            dispatch_remark = str(row.get('Dispatch Remark', '')).lower()
            account_remark = str(row.get('Account Remark', '')).lower()
            cost_remark = str(row.get('Cost Approval Remark', '')).lower()
            
            # Check if material was ready but dispatch delayed
            if 'material is ready' in ppc_remark or 'ready for dispatch' in ppc_remark:
                if pd.notna(row['Diff_PPC_Last_to_Dispatch']) and row['Diff_PPC_Last_to_Dispatch'] > 24:
                    return 'Material ready - potentially kept on hold or delay in dispatch'
            
            # Check for production delays
            if 'material will get ready' in ppc_remark or 'material will be get ready' in ppc_remark:
                return 'Production delay - material preparation in progress'
            
            # Check for payment/advance issues
            if 'waiting for advance' in account_remark or 'advance' in account_remark.lower():
                return 'Payment pending - waiting for advance payment'
            
            # Check for outstanding payments
            if 'outstanding' in account_remark:
                return 'Outstanding payment issue'
            
            # Check for credit limit issues
            if 'credit limit' in account_remark:
                return 'Credit limit exceeded'
            
            # Check for approval delays
            if pd.notna(row['Diff_OA_to_Cost_Approval']) and row['Diff_OA_to_Cost_Approval'] > 48:
                return 'Cost approval delay'
            
            # Check for PPC planning delays
            if pd.notna(row['Diff_Account_to_PPC_First']) and row['Diff_Account_to_PPC_First'] > 48:
                return 'Production planning delay'
            
            # Default reason based on bottleneck
            if row['Bottleneck_Department']:
                return f"Delay in {row['Bottleneck_Department']}"
            
            return 'Unspecified delay'
        
        self.df_orders['Delay_Reason'] = self.df_orders.apply(get_delay_reason, axis=1)
    
    def generate_output(self, output_file):
        """
        Generate final output file
        """
        print("Generating output file...")
        
        # Select columns for output (preserving original + new calculations)
        output_columns = list(self.df_orders.columns)
        
        # Remove temporary columns
        cols_to_remove = ['PPC_Timestamps', 'OA_Date_Parsed', 
                         'Cost_Approval_Timestamp', 'Account_Remark_Timestamp',
                         'Dispatch_Remark_Timestamp', 'PPC_First_Timestamp',
                         'PPC_Last_Timestamp', 'Scheduled_Dispatch_Date',
                         'Account_Timestamps', 'Max_Account_Diff_Start_TS', 
                         'Max_Account_Diff_End_TS', 'Max_Account_Diff_Days']
        
        output_columns = [col for col in output_columns if col not in cols_to_remove]
        
        # Save to Excel
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            self.df_orders[output_columns].to_excel(
                writer, sheet_name='Analysis', index=False
            )
            
            # Create summary sheet for delayed orders
            delayed_orders = self.df_orders[self.df_orders['Dispatch_Status'] == 'Delayed']
            if not delayed_orders.empty:
                summary_cols = ['OA NO', 'Tag No', 'Item Description', 'OA Date',
                              'Ideal_Dispatch_Date', 'Dispatch_Status', 
                              'Diff_OA_to_Dispatch', 'Diff_OA_to_Ideal_Dispatch', 
                              'Delayed_By_Days', 'Max_Gap_Between_Remarks_Days',
                              'Bottleneck_Stage', 'Bottleneck_Department', 
                              'Bottleneck_Duration_Hours', 'Delay_Reason']
                delayed_orders[summary_cols].to_excel(
                    writer, sheet_name='Delayed_Summary', index=False
                )

            # Create a separate bottleneck detail sheet for all orders
            detail_cols = [
                'OA NO', 'Tag No', 'Item Description', 'Dispatch_Status',
                'Bottleneck_Gap_Start_Stage', 'Bottleneck_Gap_End_Stage',
                'Bottleneck_Gap_Start_TS', 'Bottleneck_Gap_End_TS',
                'Bottleneck_Gap_Days', 'Bottleneck_Stage',
                'Bottleneck_Department', 'Bottleneck_Detail',
                'Bottleneck_Scheduled', 'Bottleneck_Scheduled_Lag_Days',
                'Scheduled_Dispatch_Date', 'PPC Remark', 'Account Remark',
                'Dispatch Remark', 'Cost Approval Remark'
            ]
            detail_cols = [col for col in detail_cols if col in self.df_orders.columns]
            self.df_orders[detail_cols].to_excel(
                writer, sheet_name='Bottleneck_Details', index=False
            )
        
        print(f"Output saved to: {output_file}")
        print(f"\nSummary Statistics:")
        print(f"Total Orders: {len(self.df_orders)}")
        print(f"On Time: {len(self.df_orders[self.df_orders['Dispatch_Status'] == 'On Time'])}")
        print(f"Delayed: {len(self.df_orders[self.df_orders['Dispatch_Status'] == 'Delayed'])}")
        print(f"Pending: {len(self.df_orders[self.df_orders['Dispatch_Status'] == 'Pending Dispatch'])}")
        
        # Show lead time not found statistics
        lead_time_not_found = len(self.df_orders[self.df_orders['Lead_Time_Days'] == "Lead time not found"])
        if lead_time_not_found > 0:
            print(f"\nWarning: {lead_time_not_found} orders have 'Lead time not found'")
            
            # Show breakdown by item category
            print("\nLead time status by Item Category:")
            category_summary = self.df_orders.groupby('Item_Category').agg({
                'Lead_Time_Days': lambda x: (x == "Lead time not found").sum()
            }).rename(columns={'Lead_Time_Days': 'Not_Found_Count'})
            category_summary['Total_Orders'] = self.df_orders.groupby('Item_Category').size()
            category_summary['Found_Count'] = category_summary['Total_Orders'] - category_summary['Not_Found_Count']
            category_summary = category_summary.sort_values('Not_Found_Count', ascending=False)
            for category, row in category_summary.iterrows():
                if row['Not_Found_Count'] > 0:
                    print(f"  {category}: {int(row['Not_Found_Count'])} not found out of {int(row['Total_Orders'])} orders")
    
    def run_analysis(self, orders_file1, orders_file2, lead_times_file, locations_file, output_file):
        """
        Run complete analysis pipeline
        """
        print("=" * 60)
        print("Sales Order Analysis Pipeline")
        print("=" * 60)
        
        self.load_data(orders_file1, orders_file2, lead_times_file, locations_file)
        self.calculate_time_differences()
        self.determine_dispatch_status()
        self.generate_output(output_file)
        
        print("=" * 60)
        print("Analysis Complete!")
        print("=" * 60)


def build_gui():
    root = tk.Tk()
    root.title('Sales Order Analyzer')
    root.geometry('760x340')
    root.resizable(False, False)

    orders_file1_var = tk.StringVar()
    orders_file2_var = tk.StringVar()
    lead_times_file_var = tk.StringVar()
    locations_file_var = tk.StringVar()
    output_file_var = tk.StringVar(value='Sales_Order_Analysis_Output.xlsx')

    def browse_file(var, title):
        path = filedialog.askopenfilename(
            title=title,
            filetypes=[('Excel files', '*.xlsx *.xls'), ('All files', '*.*')]
        )
        if path:
            var.set(path)

    def browse_output():
        path = filedialog.asksaveasfilename(
            title='Select Output File',
            defaultextension='.xlsx',
            filetypes=[('Excel files', '*.xlsx'), ('All files', '*.*')]
        )
        if path:
            output_file_var.set(path)

    def run_analysis():
        if not orders_file1_var.get().strip():
            messagebox.showerror('Missing File', 'Please select Sales Order File 1.')
            return
        if not lead_times_file_var.get().strip():
            messagebox.showerror('Missing File', 'Please select the Lead Times file.')
            return
        if not locations_file_var.get().strip():
            messagebox.showerror('Missing File', 'Please select the Location file.')
            return

        analyzer = SalesOrderAnalyzer()
        try:
            analyzer.run_analysis(
                orders_file1=orders_file1_var.get(),
                orders_file2=orders_file2_var.get(),
                lead_times_file=lead_times_file_var.get(),
                locations_file=locations_file_var.get(),
                output_file=output_file_var.get()
            )
            messagebox.showinfo('Analysis Complete', f"Output saved to:\n{output_file_var.get()}")
        except Exception as exc:
            messagebox.showerror('Analysis Failed', f"An error occurred:\n{exc}")

    file_fields = [
        ('Sales Order File 1:', orders_file1_var, lambda: browse_file(orders_file1_var, 'Select Sales Order File 1')),
        ('Sales Order File 2 (optional):', orders_file2_var, lambda: browse_file(orders_file2_var, 'Select Sales Order File 2')),
        ('Lead Times File:', lead_times_file_var, lambda: browse_file(lead_times_file_var, 'Select Lead Times File')),
        ('Location File:', locations_file_var, lambda: browse_file(locations_file_var, 'Select Location File')),
        ('Output File:', output_file_var, browse_output)
    ]

    for idx, (label_text, var, command) in enumerate(file_fields):
        label = tk.Label(root, text=label_text, anchor='w')
        label.grid(row=idx, column=0, padx=10, pady=8, sticky='w')
        entry = tk.Entry(root, textvariable=var, width=70)
        entry.grid(row=idx, column=1, padx=6, pady=8, sticky='w')
        button = tk.Button(root, text='Browse', width=11, command=command)
        button.grid(row=idx, column=2, padx=10, pady=8)

    run_button = tk.Button(root, text='Run Analysis', bg='#4CAF50', fg='white', width=20, command=run_analysis)
    run_button.grid(row=len(file_fields), column=0, columnspan=3, pady=16)

    root.mainloop()


if __name__ == "__main__":
    build_gui()
