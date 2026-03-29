import re
from collections import defaultdict
import os
import json
import FUT_SendEmail as sendemail
import FUT_ReportCapture as reportcapture
import datetime

class FUT_MemoryMonitor:
    def __init__(self):
        pass

    def check_memory_leak(self, log_path, test_case_name, test_item, test_times, email_recipient):
        pass

    def ssh_login(self, ip='192.168.20.1', username='root', password='12345678',commands=[]):

        ssh = reportcapture.remote_client(Hostname=ip, User=username, Password=password)
        log_data = ""
        for cmd in commands:
            stdin, stdout, stderr = ssh.exec_command(cmd)
            try:
                lines = stdout.readlines()
            except Exception:
                stdout._set_mode('b')
                lines = stdout.readlines()
            log_data += ''.join(str(line) for line in lines)
        return log_data

    def count_mac_clients(self, log_text):
        """
        解析 hostapd_cli list_sta 輸出，計算符合 MAC 位址格式的去重後數量。
        MAC 可包含大寫或小寫六組十六進位字元，用冒號分隔。
        """
        import re

        mac_pattern = re.compile(r'^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$', re.MULTILINE)
        macs = [m.group(0).lower() for m in mac_pattern.finditer(log_text)]  # 轉小寫避免大小寫差異重複

        unique_macs = set(macs)

        return len(unique_macs), list(unique_macs)
    
    def writefile(self, filepath, write_data):
        count, macs = self.count_mac_clients(write_data)
        print(f"找到 {count} 個 Client ")
        if not write_data:
            print("無資料可寫入檔案")
            return None

        # 取得今天日期字串，可用於檔名，例如 '20240618'
        date_str = datetime.datetime.now().strftime('%Y%m%d')

        # 解析原始檔名與副檔名
        base, ext = os.path.splitext(filepath)
        # 新檔案名稱：原始路徑 + '_' + 日期 + 副檔名
        dated_filepath = f"{base}_{date_str}{ext}"

        try:
            # 用新的檔名（當天的檔案）以 'a' 模式開啟，不同天會是不同檔案
            with open(dated_filepath, "a", encoding="utf-8") as f:
                timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                f.write(f"===== System Status Log at {timestamp} =====\n")
                f.write(f"Total {count} Clients\n")
                f.write(f"{write_data}\n")
            print(f"已寫入檔案: {dated_filepath}")
            return dated_filepath
        except Exception as e:
            print(f"寫入檔案 {dated_filepath} 發生錯誤: {e}")
            return None

if __name__ == "__main__":
    monitor = FUT_MemoryMonitor()
    commands = [
            'hostapd_cli -i wlan0 -l0 list_sta',
            'hostapd_cli -i wlan0 -l1 list_sta',
            'hostapd_cli -i wlan0 -l2 list_sta',
            'ps -aux',
            'top -b -n 1',
            'cat /proc/meminfo'
        ]
    log_text = monitor.ssh_login(commands=commands)
    writefile = monitor.writefile("SystemStatus.log",write_data=log_text)
    sendemail.SendEmail(Subjuct='controller system monitor Notification',
                    Context='Please find the attachment for controller system status log.',
                    Receiver='HC.yeh@mitrastar.com.tw;FengTing.Su@mitrastar.com.tw;',
                    Attachfile=[writefile])