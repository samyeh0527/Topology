#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import glob
import os
import re
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib as mpl
from datetime import datetime

# 嘗試指定常見中文字體（請確保系統已安裝其中一個）
mpl.rcParams['font.sans-serif'] = [
    'Noto Sans CJK TC', 'Noto Sans CJK JP', 'Noto Sans CJK SC',
    'Microsoft JhengHei', 'PingFang TC', 'SimHei', 'Arial Unicode MS'
]
mpl.rcParams['font.family'] = 'sans-serif'
mpl.rcParams['axes.unicode_minus'] = False

def expand_file_args(args_list):
    files = []
    for arg in args_list:
        matched = glob.glob(arg)
        if matched:
            files.extend(matched)
        else:
            files.append(arg)
    # 保留順序並去重
    seen = set()
    out = []
    for f in files:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out

def parse_processes_arg(proc_args):
    # proc_args 為 list，元素可能是 "a,b" 或單一名稱
    procs = []
    if not proc_args:
        return procs
    for item in proc_args:
        for sub in item.split(','):
            name = sub.strip()
            if name:
                procs.append(name)
    return procs

def read_and_prefix(csv_paths, selected_procs=None, match_mode='exact', ignore_case=True):
    parts = []
    for p in csv_paths:
        try:
            df = pd.read_csv(p)
        except Exception as e:
            print(f"cant' read {p}: {e}")
            continue

        if 'process' not in df.columns:
            print(f"{p} can't found  'process' cloum，skip")
            continue

        # melt 成長格式
        melted = df.melt(id_vars=['process'], var_name='timestamp', value_name='vsz')

        # 解析 timestamp 與 vsz
        melted['timestamp'] = pd.to_datetime(melted['timestamp'], errors='coerce')
        melted['vsz'] = pd.to_numeric(melted['vsz'], errors='coerce')

        # 去除解析失敗的列
        melted = melted.dropna(subset=['timestamp', 'vsz'])

        # 篩選 process（若 selected_procs 為空則不篩選）
        if selected_procs:
            flags = re.IGNORECASE if ignore_case else 0
            if match_mode == 'exact':
                if ignore_case:
                    mask = melted['process'].str.lower().isin([s.lower() for s in selected_procs])
                else:
                    mask = melted['process'].isin(selected_procs)
            elif match_mode == 'substr':
                # 建 pattern 為多個子字串的 OR（escape）
                flags = re.IGNORECASE if ignore_case else 0
                pattern = '|'.join(re.escape(s) for s in selected_procs)
                mask = melted['process'].str.contains(pattern, regex=True, flags=flags, na=False)
            elif match_mode == 'regex':
                flags = re.IGNORECASE if ignore_case else 0
                pattern = '|'.join(f'(?:{p})' for p in selected_procs)
                mask = melted['process'].str.contains(pattern, regex=True, flags=flags, na=False)
            else:
                mask = pd.Series([True] * len(melted), index=melted.index)
            melted = melted[mask]

        # 加上檔名 prefix（不含副檔名）
        base = os.path.splitext(os.path.basename(p))[0]
        melted['process_pref'] = base + ' - ' + melted['process'].astype(str)

        # 保留檔案來源欄（可選）
        melted['source_file'] = os.path.basename(p)

        if not melted.empty:
            parts.append(melted)

    if not parts:
        return None

    combined = pd.concat(parts, ignore_index=True)
    return combined

def plot_separate(df, title="VSZ Line chart", save_to=None):
    plt.figure(figsize=(12, 6))
    ax = plt.gca()

    groups = df.groupby('process_pref')
    for name, group in groups:
        g = group.sort_values('timestamp')
        ax.plot(g['timestamp'], g['vsz'], marker='o', linestyle='-', label=name, linewidth=1)

    # 美化 X 軸
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d\n%H:%M:%S'))
    plt.xticks(rotation=45, ha='right')

    plt.xlabel('Time')
    plt.ylabel('VSZ')
    plt.title(title)
    plt.grid(True, linestyle='--', alpha=0.4)
    plt.legend(loc='best', fontsize='small')
    plt.tight_layout()

    if save_to:
        plt.savefig(save_to, dpi=150)
        print(f"saving: {save_to}")

    #plt.show()
    create_img_time = datetime.now().strftime('%Y%m%d%H%M%S')
    plt.savefig(f'{create_img_time}.png', dpi=150)
    print(f'saving: {create_img_time}.png')

def main():
    parser = argparse.ArgumentParser(description='讀多個 CSV（不合併）並可選擇要繪製的 process')
    parser.add_argument('files', nargs='+', help='CSV 檔案或 glob 模式 (例如 "*.csv")')
    parser.add_argument('--processes', '-p', nargs='+', help='要篩選的 process 名稱，可多個或以逗號分隔 (e.g. -p ubusd -p "beerocks_agent,hosts-manager")')
    parser.add_argument('--match-mode', choices=['exact', 'substr', 'regex'], default='exact',
                        help='比對模式：exact（完全相符）、substr（子字串）、regex（正規表示式）')
    parser.add_argument('--ignore-case', action='store_true', help='比對時忽略大小寫')
    parser.add_argument('--save', '-s', help='將圖存成檔案 (例如 out.png)')
    parser.add_argument('--save-csv', help='將篩選後的合併資料存成 CSV (例如 out_filtered.csv)')
    args = parser.parse_args()

    file_list = expand_file_args(args.files)
    if not file_list:
        print("未找到任何檔案")
        return

    selected_procs = parse_processes_arg(args.processes) if args.processes else []
    if selected_procs:
        print("篩選 process：", selected_procs)
        print("比對模式：", args.match_mode, " 忽略大小寫：", args.ignore_case)
    else:
        print("未指定 process，將繪製所有 process")

    df = read_and_prefix(file_list,
                         selected_procs=selected_procs,
                         match_mode=args.match_mode,
                         ignore_case=args.ignore_case)
    if df is None or df.empty:
        print("沒有可繪製或輸出的資料（可能篩選後為空）")
        return

    # 若需要輸出 CSV
    if args.save_csv:
        df.to_csv(args.save_csv, index=False)
        print(f"已匯出篩選後的合併 CSV: {args.save_csv}")

    plot_separate(df, save_to=args.save)

if __name__ == '__main__':
    main()