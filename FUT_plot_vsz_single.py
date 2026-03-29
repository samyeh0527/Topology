#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import glob
import os
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib as mpl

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

def read_and_prefix(csv_paths):
    parts = []
    for p in csv_paths:
        try:
            df = pd.read_csv(p)
        except Exception as e:
            print(f"無法讀取 {p}: {e}")
            continue

        if 'process' not in df.columns:
            print(f"{p} 中找不到 'process' 欄，跳過")
            continue

        # melt 成長格式
        melted = df.melt(id_vars=['process'], var_name='timestamp', value_name='vsz')

        # 解析 timestamp 與 vsz
        melted['timestamp'] = pd.to_datetime(melted['timestamp'], errors='coerce')
        melted['vsz'] = pd.to_numeric(melted['vsz'], errors='coerce')

        # 去除解析失敗的列
        melted = melted.dropna(subset=['timestamp', 'vsz'])

        # 加上檔名 prefix（不含副檔名）
        base = os.path.splitext(os.path.basename(p))[0]
        melted['process_pref'] = base + ' - ' + melted['process'].astype(str)

        # 保留檔案來源欄（可選）
        melted['source_file'] = os.path.basename(p)

        parts.append(melted)

    if not parts:
        return None

    combined = pd.concat(parts, ignore_index=True)
    return combined

def plot_separate(df, title="VSZ 時間折線圖（各檔案分開）", save_to=None):
    # 對每一個 process_pref 畫一條線（不做跨檔案合併）
    plt.figure(figsize=(12, 6))
    ax = plt.gca()

    # 依 source_file -> process_pref 分組繪圖，但用 process_pref 作 label
    groups = df.groupby('process_pref')
    for name, group in groups:
        # 將資料依 timestamp 排序，以免線亂跳
        g = group.sort_values('timestamp')
        ax.plot(g['timestamp'], g['vsz'], marker='o', linestyle='-', label=name, linewidth=1)

    # 美化 X 軸
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d\n%H:%M:%S'))
    plt.xticks(rotation=45, ha='right')

    plt.xlabel('時間')
    plt.ylabel('VSZ')
    plt.title(title)
    plt.grid(True, linestyle='--', alpha=0.4)
    plt.legend(loc='best', fontsize='small')
    plt.tight_layout()

    if save_to:
        plt.savefig(save_to, dpi=150)
        print(f"已儲存圖檔: {save_to}")

    plt.show()

def main():
    parser = argparse.ArgumentParser(description='讀多個 CSV（不合併），每個 process 名稱前加檔名再繪圖')
    parser.add_argument('files', nargs='+', help='CSV 檔案或 glob 模式 (例如 "*.csv")')
    parser.add_argument('--save', '-s', help='將圖存成檔案 (例如 out.png)')
    args = parser.parse_args()

    file_list = expand_file_args(args.files)
    if not file_list:
        print("未找到任何檔案")
        return

    df = read_and_prefix(file_list)
    if df is None or df.empty:
        print("沒有可繪製的資料")
        return

    plot_separate(df, save_to=args.save)

if __name__ == '__main__':
    main()