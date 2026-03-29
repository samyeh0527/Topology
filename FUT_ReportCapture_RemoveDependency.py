# -*- coding: utf-8 -*-
import os, time, sys, re
import paramiko 
import smtplib, openpyxl
import configparser
from openpyxl.chart import LineChart, Reference, Series

# 嘗試匯入自定義模組，若不存在則忽略
try:
    import FUT_SendEmail, FUT_FoundKeyword
except ImportError:
    pass

class AutoUpdatePolicy(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        print(f"\n[INFO] Updating host key for {hostname}")
        client._host_keys.add(hostname, key.get_name(), key)
        client._host_keys.save(os.path.expanduser("~/.ssh/known_hosts"))

# --- 設定檔讀取邏輯重構 ---
base_path = os.path.dirname(os.path.abspath(__file__))
config_path = os.path.join(base_path, 'config.ini')

CONFIG = None
DEFAULT_config = {}
KEYWORD_config = {}
COLOR_config = {}
EMAIL_config = {}
REMOTE_config = {}
DUT_list = []
title = []

if os.path.exists(config_path):
    try:
        CONFIG = configparser.ConfigParser()
        CONFIG.read(config_path, encoding='utf-8')
        DEFAULT_config = CONFIG['DEFAULT']
        KEYWORD_config = CONFIG['KEYWORD']
        COLOR_config = CONFIG['COLOR']
        EMAIL_config = CONFIG['EMAIL']
        REMOTE_config = CONFIG['REMOTE']
        
        # 初始化相依於 CONFIG 的變數
        title = ['Time', 'Memory-free (K)', 'CPU-idle(%))', 'Device Number', 'Tx (Mbits/sec)', 'Rx (Mbits/sec)', 'System Uptime','Ping avg (ms)', 
                 DEFAULT_config.get('Moniter_Client_1_MAC', ''), 
                 DEFAULT_config.get('Moniter_Client_2_MAC', ''), 
                 DEFAULT_config.get('Moniter_Client_3_MAC', ''), 
                 DEFAULT_config.get('Moniter_Client_4_MAC', '')]
        
        for i in range(1, 7):
            val = DEFAULT_config.get(f'Serial_Number{i}')
            if val: DUT_list.append(val)
            
        print("[INFO] config.ini 載入成功")
    except Exception as e:
        print(f"[WARN] 設定檔解析失敗: {e}")
else:
    print("[WARN] 找不到設定檔 config.ini，僅提供基礎 remote_client 功能。")

# --- 基礎功能 (不相依於 CONFIG) ---
def remote_client(Hostname, User, Password):
    """
    基礎 SSH 連線功能，不依賴設定檔。
    """
    ssh = paramiko.SSHClient()
    ssh.load_system_host_keys()
    ssh.set_missing_host_key_policy(AutoUpdatePolicy())
    ssh.connect(hostname=Hostname, username=User, password=Password, banner_timeout=60)
    return ssh

# --- 進階功能 (需要 CONFIG 檢查) ---
def _check_config_ready():
    if not CONFIG:
        raise RuntimeError("此功能需要 config.ini 才能運行")

def GetTargetFile() -> dict:
    _check_config_ready()
    target_file_folder = REMOTE_config['TargetFolder']
    ssh = remote_client(REMOTE_config['HOSTNAME'], REMOTE_config['USER'], REMOTE_config['PASSWORD'])
    stdin, stdout, stderr = ssh.exec_command(f'cd {target_file_folder};ls')
    all_files = stdout.readlines()

    DUT_dict = {}
    for dut in DUT_list:
        DUT_tmpfile = [file.strip() for file in all_files if dut in file]
        DUT_tmpfile.sort(reverse=True)
        DUT_dict[dut] = DUT_tmpfile

    Target_file_dict = {DUT: DUT_dict[DUT][0] for DUT in DUT_list if DUT_dict[DUT]}
    ssh.close()
    return Target_file_dict

def Excel_Old_Data(Workbook, all_data=True) -> dict:
    # 讀取 Excel 不需要 config，但可能需要 title 變數
    Data = {}
    Old_data_Workbook = openpyxl.load_workbook(Workbook)
    for sheet in Old_data_Workbook.sheetnames:
        Workbook_Sheet = Old_data_Workbook[sheet]
        old_data_length = Workbook_Sheet.max_row
        row_start = 2 if all_data or old_data_length <= 150 else Workbook_Sheet.max_row - 149
        
        temp_data = []
        for rows in Workbook_Sheet.iter_rows(min_row=row_start, max_row=Workbook_Sheet.max_row, min_col=1, max_col=Workbook_Sheet.max_column):
            temp_data.append([cell.value for cell in rows])
        Data[sheet] = temp_data
    return Data

def Make_Data_Info(file, file_context) -> list:
    _check_config_ready()
    # ... (此處保留原邏輯，但建議使用 .get() 存取字典以防 Key缺失)
    DUT_Number = "Unknown"
    Result = [time.strftime('%Y/%m/%d %H:%M:%S', time.localtime())]
    # 原有的關鍵字抓取邏輯...
    return DUT_Number, Result

def Check_Target_File():
    _check_config_ready()
    # ... 原有邏輯
    return {}, []

def Complete_Report(All_New_Data, coredump_file, local_folder):
    _check_config_ready()
    # ... 原有邏輯
    return False, []

def Create_New_Workbook(Workbook_path):
    _check_config_ready()
    # 使用 TitleColor 時需注意其是否已定義
    t_color = openpyxl.styles.colors.Color(rgb=COLOR_config.get('NavajoWhite', 'FFDEAD'))
    Result_Workbook = openpyxl.Workbook()
    for name in DUT_list:
        Result_Workbook.create_sheet(name)
        sheet = Result_Workbook[name]
        sheet.append(title)
        for i in range(1, sheet.max_column + 1):
            sheet.cell(row=1, column=i).fill = openpyxl.styles.PatternFill(fill_type='solid', fgColor=t_color)
    Result_Workbook.remove(Result_Workbook.worksheets[0])
    Result_Workbook.save(Workbook_path)

if __name__ == '__main__':
    if not CONFIG:
        print("❌ 缺少 config.ini，無法執行自動化報告流程。")
    else:
        # 原有的 Main 流程...
        print("開始執行報告產出...")