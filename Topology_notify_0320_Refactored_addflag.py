import re
import os
import json
from collections import defaultdict
import FUT_SendEmail as sendemail
import FUT_ReportCapture_RemoveDependency as reportcapture
import FUT_Graphtopology as FUT_Graphtopology
from FUT_RoamCheck import device_backhaul_data, Check_Beerock

class TopologyExtractor:
    NICKNAMES = {
        "80:ea:0b:06:27:10": "Jerry_Controller(WE4600)",
        "90:9f:22:b1:32:90": "HC_Repeater",
        "10:71:b3:74:94:c8": "Andrew_AP",
        "90:9f:22:b1:32:08": "Edith_Repeater",
        "90:9f:22:b1:31:90": "Jason_Repeater",
        "90:9f:22:b1:31:4b": "R401_Repeater",
        "90:9f:22:b1:31:f8": "Zayn_Repeater"
    }

    def parse_mesh_log(self, file_content, backhaul_raw_lines):
        device_data, leading_counts, mac_iptable = [], [], {}
        lines = file_content.splitlines()

        for line in lines:
            mac, ip = self.extract_mac_ip_mapping(line)
            if mac and ip and not ip.startswith('169.254.') and ip != '192.168.1.2':
                mac_iptable[mac] = ip
            
            if 'Agent' in line:
                indent = len(line) - len(line.lstrip(' \t'))
                if indent > 0:
                    leading_counts.append(indent)
                    info = self._parse_single_device(line.strip(), indent, mac_iptable)
                    if info: device_data.append(info)

        top_type = 'Star topology' if len(set(leading_counts)) <= 1 else 'Daisy topology'
        final_list, context, has_changes = self.sync_and_save_data(device_data, backhaul_raw_lines)
        
        return top_type, final_list, context, has_changes

    def extract_mac_ip_mapping(self, arp_data):
        pattern = re.compile(r"\(?([\d\.]+)\)?\s+at\s+([\w:]+)", re.IGNORECASE)
        match = pattern.search(arp_data)
        return (match.group(2).lower(), match.group(1).lower()) if match else ('', '')

    def _parse_single_device(self, raw_data, leading_count, mac_iptable):
        pattern = r"Device\[(\d+)\]: name: (.*?), mac: ([\w:]+) LinkType: (\S+)"
        match = re.search(pattern, raw_data)
        if match:
            mac = match.group(3).lower()
            return {
                "DeviceIndex": int(match.group(1)),
                "Name": match.group(2),
                "MAC": mac,
                "IPv4": mac_iptable.get(mac, 'None'),
                "LinkType": match.group(4),
                "LeadingCount": leading_count, # 修正：補回繪圖必要的欄位
                "NickName": self.NICKNAMES.get(mac),
            }
        return None

    def sync_and_save_data(self, new_data, backhaul_raw_lines, file_path="device_data.json"):
        context, existing_data, has_changes = "", [], False

        if os.path.exists(file_path):
            with open(file_path, "r") as f:
                try: existing_data = json.load(f)
                except: existing_data = []
        else:
            has_changes = True 

        context += f"Existing: {len(existing_data)} | New: {len(new_data)}\n{'-' * 40}\n"
        
        old_map = {d['MAC']: d for d in existing_data}
        new_map = {d['MAC']: d for d in new_data}

        # 1. 檢查消失
        for mac in old_map:
            if mac not in new_map:
                context += f"[ALARM] Device Disappeared: {old_map[mac].get('NickName') or mac}\n"
                has_changes = True

        # 2. 檢查新增或關鍵變更
        for mac, ndata in new_map.items():
            if mac not in old_map:
                context += f"[ALARM] New Device: {ndata.get('NickName') or mac}\n"
                has_changes = True
            else:
                # 關鍵比對：IP, 連線方式, 或是拓撲層級(LeadingCount)有變
                for key in ['IPv4', 'LinkType', 'LeadingCount']:
                    if str(old_map[mac].get(key)) != str(ndata.get(key)):
                        context += f"[ALARM] {ndata.get('NickName') or mac} {key} changed.\n"
                        has_changes = True

        # 排序後繪圖
        sorted_data = sorted(new_data, key=lambda x: x.get("DeviceIndex", 0))
        
        # 這裡會用到 LeadingCount，現在已經補回去了
        topology_graph = FUT_Graphtopology.TopologyDrawer.draw_topology_graph(sorted_data)
        context += f"\nTopology Graph:\n{topology_graph}\n"

        # 處理 Backhaul 資料
        if backhaul_raw_lines:
            parsed_bh = device_backhaul_data.parse_device_logs(backhaul_raw_lines)
            with open('device_backhaul_data.json', 'w') as f:
                json.dump(parsed_bh, f, indent=2)

        # 存檔前清理 children
        save_list = []
        for d in sorted_data:
            temp = d.copy()
            temp.pop('children', None)
            save_list.append(temp)

        with open(file_path, "w") as f:
            json.dump(save_list, f, indent=4)

        return sorted_data, context, has_changes

    def parse_extra_info(self, log_lines):
        info = {"mem": "N/A", "uptime": "N/A", "conn": "N/A"}
        for line in log_lines:
            if "Available" in line: info["mem"] = line.strip()
            elif "up" in line and "load average" in line: info["uptime"] = line.strip()
            elif "connected time" in line: info["conn"] = line.strip()
        return info

if __name__ == "__main__":
    CONFIG = {'IP': '192.168.20.1', 'USER': 'root', 'PASS': '12345678'}
    extractor = TopologyExtractor()

    try:
        ssh_gw = reportcapture.remote_client(Hostname=CONFIG['IP'], User=CONFIG['USER'], Password=CONFIG['PASS'])
        _, stdout, _ = ssh_gw.exec_command('arp; /opt/prplmesh/bin/prplmesh_cli -c conn_map')
        full_log = "".join(stdout.readlines())
        ssh_gw.close()

        # 1. 取得拓撲與變動狀態
        top_type, device_list, email_body, has_changes = extractor.parse_mesh_log(full_log, None)

        # 2. 多節點診斷 (不論有無變動都執行，以便更新 device_list 供附件使用)
        diag_section = f"\n{'='*20} Node Diagnostics {'='*20}\n"
        diag_cmd = "cat /proc/meminfo | grep Available; uptime; iw dev sta2 station dump | grep 'connected time'"
        
        for dev in device_list:
            ip = dev.get("IPv4")
            if ip and ip != 'None' and not ip.startswith('169.254.'):
                try:
                    ssh_node = reportcapture.remote_client(Hostname=ip, User=CONFIG['USER'], Password=CONFIG['PASS'])
                    _, n_out, _ = ssh_node.exec_command(diag_cmd)
                    extra = extractor.parse_extra_info(n_out.readlines())
                    # 更新至列表物件
                    dev.update({"Mem": extra["mem"], "Uptime": extra["uptime"], "Sta2_Time": extra["conn"]})
                    diag_section += f"\n[{dev.get('NickName') or ip}]\n -> {extra['mem']}\n -> {extra['uptime']}\n\n"
                    ssh_node.close()
                except:
                    diag_section += f"[{dev.get('NickName') or ip}] -> Connection Failed\n\n"
        print(f'[DEBUG] show all info {diag_section}')
        # 3. 只有當 has_changes 為 True 時才寄信
        if has_changes:
            print("[STATUS] Changes detected. Sending report...")
            sendemail.SendEmail(
                Subjuct=f'Topology ALERT - Changes Detected ({top_type})',
                Context=email_body + diag_section,
                Receiver='HC.yeh@mitrastar.com.tw;FengTing.Su@mitrastar.com.tw;Zayn.Chen@mitrastar.com.tw',
                Attachfile=['device_data.json']
            )
        else:
            print("[STATUS] No changes. Skip Email.")

    except Exception as e:
        print(f"[CRITICAL ERROR]: {e}")