import os
import csv
import datetime
import tempfile
import shutil

from click import command
import FUT_ReportCapture as reportcapture
import json
from typing import Any, Dict, List, Union
import subprocess
import shutil
import ipaddress


def ssh_login(ip='192.168.20.1', username='root', password='12345678',commands='ps aux --sort=-%mem | head -n 25'):

    ssh = reportcapture.remote_client(Hostname=ip, User=username, Password=password)
    log_data = ""
    stdin, stdout, stderr = ssh.exec_command(commands)
    try:
        lines = stdout.readlines()
    except Exception:
        stdout._set_mode('b')
        lines = stdout.readlines()
        print(f'exception : {lines}')
    log_data += ''.join(str(line) for line in lines)
    print(log_data)
    return log_data

def make_proc_key(command, extra_tokens=2):
    """
    由 command 字串建立可區分實例的 key。
    - 會取可執行檔的 basename（例如 /opt/.../beerocks_fronthaul -> beerocks_fronthaul）
    - 然後再附加最多 extra_tokens 個後續 token（預設 2），例如 "-i wlan0"
    """
    toks = command.split()
    if not toks:
        return ''
    name = os.path.basename(toks[0])
    if extra_tokens <= 0 or len(toks) == 1:
        return name
    # 取接下來的 token（最多 extra_tokens）
    extra = toks[1:1+extra_tokens]
    if extra:
        return f"{name} {' '.join(extra)}"
    return name

def parse_ps_text(text, extra_tokens=2):
    """
    解析 ps 輸出成 dict: proc_key -> total_vsz (int)
    - extra_tokens: 每個 key 要包含 executable 後面的幾個 token（用來區分不同實例）
    - 若相同 proc_key 出現多次（例如同一 command 被多個 PID 啟動），則將 VSZ 加總
    """
    result = {}
    for line in text.splitlines():
        line = line.rstrip()
        if not line:
            continue
        if "ps aux" in line or line.strip().startswith("USER") or line.startswith("root@"):
            continue
        parts = line.split(None, 10)
        if len(parts) < 11:
            continue
        try:
            vsz = int(parts[4])
        except (ValueError, IndexError):
            continue
        command = parts[10]
        print(f"Parsed line: COMMAND='{command}', VSZ={vsz}")
        key = make_proc_key(command, extra_tokens=extra_tokens)
        if not key:
            continue
        result[key] = result.get(key, 0) + vsz
    return result

def append_to_csv(csv_path, data_dict, timestamp=None):
    """
    將 data_dict (proc_name -> vsz int) append 到 csv。
    若 csv 不存在則建立；若有新 process，新增列。
    每次新增一個 timestamp 欄位（預設為 now ISO 秒精度）。
    """
    if timestamp is None:
        # 使用不含冒號的格式也可，但 CSV header 可以包含冒號，這裡使用 ISO 不含微秒
        timestamp = datetime.datetime.now().isoformat(timespec='seconds')

    # 讀取現有 CSV
    if os.path.exists(csv_path):
        with open(csv_path, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or ['process']
            rows = list(reader)
    else:
        fieldnames = ['process']
        rows = []

    existing_times = [fn for fn in fieldnames if fn != 'process']

    # 準備新欄位（timestamp）
    new_fieldnames = ['process'] + existing_times + [timestamp]

    # 建立 map: process -> row dict (方便更新)
    proc_to_row = {}
    for r in rows:
        proc_to_row[r['process']] = r

    # 更新/新增每一個已有的 row：把新欄填上此次值或空
    for proc, row in proc_to_row.items():
        val = data_dict.get(proc)
        row[timestamp] = str(val) if val is not None else ''

    # 對 data_dict 裡新出現的 process，新增 row（先前欄位留空）
    for proc, vsz in data_dict.items():
        if proc not in proc_to_row:
            new_row = {'process': proc}
            # 先前欄位填空
            for t in existing_times:
                new_row[t] = 0
            new_row[timestamp] = str(vsz)
            proc_to_row[proc] = new_row

    # 若 CSV 中有些 process 不是這次的（data_dict 沒有），則已在上面用 '' 填好 timestamp 欄
    # 準備輸出 rows，保持原有 rows 的順序，然後把新 process append 到後面
    output_rows = []
    seen = set()
    for r in rows:
        proc = r['process']
        output_rows.append(proc_to_row[proc])
        seen.add(proc)
    # append 新 process
    for proc, row in proc_to_row.items():
        if proc not in seen:
            output_rows.append(row)

    # 寫回 CSV（先寫到 temp 檔，再 replace）
    dirn = os.path.dirname(csv_path) or '.'
    with tempfile.NamedTemporaryFile('w', delete=False, newline='', encoding='utf-8', dir=dirn) as tf:
        writer = csv.DictWriter(tf, fieldnames=new_fieldnames)
        writer.writeheader()
        for r in output_rows:
            # 確保每個欄位都有字串值（若沒有則填空）
            out_row = {fn: (r.get(fn, '') if r.get(fn, '') is not None else '') for fn in new_fieldnames}
            writer.writerow(out_row)
        tmpname = tf.name
    shutil.move(tmpname, csv_path)
    print(f"Updated CSV: {csv_path} (added column {timestamp})")

def load_json(source: Union[str, bytes, dict, list]):

    """
    載入 JSON。
    - 如果 source 是 dict/list，直接回傳。
    - 如果 source 是 bytes/str，會先嘗試當作 JSON 字串解析；若解析失敗，會當作檔案路徑打開並讀取 JSON。
    - 回傳解析後的 Python 結構（dict 或 list）。
    """
    if isinstance(source, (dict, list)):
        return source
    if isinstance(source, (bytes, bytearray)):
        source = source.decode('utf-8')
    if isinstance(source, str):
        # 先嘗試當作 JSON 字串解析
        try:
            return json.loads(source)
        except json.JSONDecodeError:
            # 當作檔案路徑載入
            with open(source, 'r', encoding='utf-8') as f:
                return json.load(f)
    raise TypeError("Unsupported source type for load_json")

def extract_devices(data: Union[dict, list], key_field: str = 'MAC') -> Dict[str, Dict[str, Any]]:
    """
    從載入的資料取出 device 資訊並存成 dict。
    - data 可以是單個 dict（單一 device）或 list（多個 device）。
    - key_field 指定用哪個欄位當作回傳 dict 的 key（預設 'MAC'）。
    - 回傳格式: { key_value: {DeviceIndex:..., Name:..., MAC:..., IPv4:..., LinkType:..., NickName:...}, ... }
    """
    devices: Dict[str, Dict[str, Any]] = {}

    items: List[dict]
    if isinstance(data, dict):
        items = [data]
    elif isinstance(data, list):
        items = [it for it in data if isinstance(it, dict)]
    else:
        return devices

    for idx, item in enumerate(items):
        # 取得作為 key 的值，若沒有則退而求其次
        key_val = item.get(key_field) or item.get('DeviceIndex') or item.get('NickName') or f'unknown_{idx}'
        devices[str(key_val)] = {
            'DeviceIndex': item.get('DeviceIndex'),
            'Name': item.get('Name'),
            'MAC': item.get('MAC'),
            'IPv4': item.get('IPv4'),
            'LinkType': item.get('LinkType'),
            'NickName': item.get('NickName'),
        }
    return devices


def is_online(host="8.8.8.8") -> bool:
    """
    用 ping 指令檢查是否能連上指定主機（預設 Google DNS 8.8.8.8）
    回傳 True 表示正常連線，False 表示失敗。
    同時印出 debug 日誌。
    """
    import platform
    param = "-n" if platform.system().lower() == "windows" else "-c"

    try:
        timeout_param = "-w" if platform.system().lower() == "windows" else "-W"
        timeout_value = "1000" if platform.system().lower() == "windows" else "1"

        print(f"DEBUG: 執行 ping {host} 指令中...")
        completed = subprocess.run(
            ["ping", param, "5", timeout_param, timeout_value, host],
            capture_output=True, text=True
        )

        print("DEBUG: ping 指令 returncode =", completed.returncode)
        print("DEBUG: ping 指令輸出：")
        print(completed.stdout)

        if completed.returncode == 0:
            print("DEBUG: ping 判斷：線上")
            return True
        else:
            print("DEBUG: ping 判斷：不在線上")
            return False
    except Exception as e:
        print(f"DEBUG: ping 指令執行失敗，例外：{e}")
        return False

def memory_usage(ip,NickName='Controller'):

    #Controller Memory Usage Logging
    lines = ssh_login(ip=ip)
    data = parse_ps_text(lines)
    csv_file = f"{NickName}_mem_usage.csv"
    append_to_csv(csv_file, data)

def read_devices():
    data = load_json('device_data.json')
    devices_dict = extract_devices(data, key_field='NickName')
    for k, v in devices_dict.items():
        print(f"{k}: {v['IPv4']}")
        result = is_online(v['IPv4'])
        print(f"{k} ping result :{result}")
        devices_dict[k]['is_online'] = result
    return devices_dict

def normalize_mac(mac: str, validate: bool = True) -> str:
    import re
    if mac is None:
        raise ValueError("mac is None")
    s = mac.strip().replace(':', '').lower()
    if validate:
        if not re.fullmatch(r'[0-9a-f]{12}', s):
            raise ValueError(f"invalid MAC after normalization: {s}")
    return s

if __name__ == "__main__":
    # 範例運行
    lines = """
root@WE4600-11556:/tmp/home/root# ps aux --sort=-%mem | head -n 25
USER       PID %CPU %MEM    VSZ   RSS TTY      STAT START   TIME COMMAND
root      3658  1.8  4.9  56036 49624 ?        S    Jan19  25:12 /opt/prplmesh/bin/beerocks_controller
ubus      1001  0.6  4.2  43344 42496 ?        S    Jan15  49:37 /sbin/ubusd
tr181_a+  4702  0.1  3.6  40472 36820 ?        S    Jan15  12:24 hosts-manager -D
root      3030  0.6  2.9  35452 30192 ?        S    Jan15  49:40 gmap-server -D
root      3659  0.3  1.6  24072 16684 ?        Sl   Jan19   4:53 /opt/prplmesh/bin/beerocks_agent
root      4271  5.4  1.5  21316 15980 ?        S    Jan15 390:41 wld
root      2610  0.0  1.4  19088 14540 ?        Sl   Jan15   0:32 /usr/bin/obuspa -l syslog -v 3 -t /var/cert/ca -r /etc/config/obuspa_param_reset.txt -f /var/obuspa.db
root      3108  0.0  1.3  16328 13592 ?        S    Jan15   0:46 tr181-firewall -D
nobody    6117  0.2  1.3  19284 13252 ?        Sl   Jan15  19:17 zhttpd -p 80 -s 443 -P /var/run/zhttpd.pid
root      4334  0.2  1.2  14196 12128 ?        S    Jan15  17:03 gmap-client -D
root      3966  0.2  1.1  17856 11468 ?        Sl   Jan19   3:48 /opt/prplmesh/bin/beerocks_fronthaul -i wlan0
root      3968  1.0  1.1  17856 11364 ?        Sl   Jan19  14:23 /opt/prplmesh/bin/beerocks_fronthaul -i wlan1
root     24759  2.7  1.1  16668 11156 ?        Sl   Jan16 156:29 /usr/sbin/syslog-ng --foreground -f /etc/syslog-ng.conf --stderr
root      4392  0.0  1.0  15412 10860 ?        S    Jan15   1:27 dm_event
root      3980  0.2  1.0  17792 10488 ?        Sl   Jan19   3:35 /opt/prplmesh/bin/beerocks_fronthaul -i wlan2
root      2469  0.2  0.9  11728  9344 ?        S    Jan15  17:38 netmodel-clients -D
root      2818  0.0  0.9  17656  9240 ?        S    Jan15   1:14 tr181-device -D
root      9081  2.4  0.9  13892  9088 ?        S    Jan19  32:47 hostapd -st /tmp/wlan0_hapd.conf /tmp/wlan1_hapd.conf /tmp/wlan2_hapd.conf
root      3653  0.0  0.8  16428  8732 ?        S    Jan19   0:55 /opt/prplmesh/bin/ieee1905_transport
root      5588  0.0  0.7  14104  7436 ?        Sl   Jan15   0:53 ztr69
root      2138  0.0  0.7  12376  7240 ?        S    Jan15   0:07 tr181-syslog -D
root      5239  0.2  0.6  13004  6896 ?        Sl   Jan15  19:13 zhttpd_rest -s 20443
tr181_a+  2872  0.1  0.6   8712  6712 ?        S    Jan15   9:01 dhcpv4-manager -D
root      4940  0.2  0.6  11292  6684 ?        Sl   Jan15  19:25 /bin/zcmd
root      4940  0.2  0.6  11292  6684 ?        Sl   Jan15  19:25 /bin/zcmd123
"""

    memory_usage('192.168.20.1')
    devices_dict_status = read_devices()
    for k, v in devices_dict_status.items():
        if devices_dict_status[k]['is_online'] == True:
            if v['NickName'] is not None :
                memory_usage(ip=v['IPv4'], NickName=v['NickName'])
            else:
                normalize_address = normalize_mac(mac=v['MAC'], validate=False)
                memory_usage(ip=v['IPv4'], NickName=normalize_address)