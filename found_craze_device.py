import paramiko
import collections

def analyze_behavior(ssh, target_ip):
    """分析特定 IP 的目的地分佈"""
    cmd = f"grep '{target_ip}' /proc/net/nf_conntrack | awk '{{for(i=1;i<=NF;i++) if($i ~ /^dst=/) {{print $i; break}}}}' | sort | uniq -c | sort -nr | head -n 5"
    _, stdout, _ = ssh.exec_command(cmd)
    results = []
    for line in stdout.readlines():
        results.append(line.strip())
    return results

def fetch_pro_stats(host, username, password):
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        ssh.connect(host, username=username, password=password)
        
        # 抓取連線數據
        _, stdout_conn, _ = ssh.exec_command("cat /proc/net/nf_conntrack")
        lines = stdout_conn.readlines()
        ip_counts = collections.Counter()
        
        for line in lines:
            parts = line.split()
            src_ip = next((p.split('=')[1] for p in parts if p.startswith('src=')), "0.0.0.0")
            ip_counts[src_ip] += 1

        print(f"\n{'IP Address':<20} | {'Sessions':<10} | {'Behavior Analysis'}")
        print("-" * 80)
        
        for ip, count in ip_counts.most_common(10):
            behavior = ""
            if ip == "0.0.0.0":
                behavior = "⚠️ DHCP/Broadcast Storm"
            elif count > 100:
                # 針對高連線 IP 進行深度掃描
                destinations = analyze_behavior(ssh, ip)
                if any("224.0.0" in d or "255.255.255.255" in d for d in destinations):
                    behavior = "🚨 Multicast Flood (LLMNR/mDNS)"
                else:
                    behavior = "🔥 High Traffic Load"
            
            print(f"{ip:<20} | {count:<10} | {behavior}")
            
            # 如果是高風險設備，列出前三大目的地
            if behavior and ip != "0.0.0.0":
                for d in analyze_behavior(ssh, ip)[:2]:
                    print(f"  └─ Top Dest: {d}")

    finally:
        ssh.close()

if __name__ == "__main__":
    fetch_pro_stats('192.168.20.1', 'root', '12345678')