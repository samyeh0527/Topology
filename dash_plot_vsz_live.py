#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import glob
import os
import pandas as pd
from datetime import datetime
from time import time
import tempfile
import json

import dash
from dash import dcc, html, Input, Output, State
import plotly.graph_objs as go

# ---------- 輔助函式 ----------
def expand_files(args_list):
    files = []
    for a in args_list:
        m = glob.glob(a)
        if m:
            files.extend(m)
        else:
            files.append(a)
    # 去重保留順序
    seen = set()
    out = []
    for f in files:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out

def safe_read_csv(path):
    # 嘗試讀檔，若檔案正在寫入或被鎖可能失敗 -> 回傳 None
    try:
        df = pd.read_csv(path)
        return df
    except Exception:
        return None

def load_and_prefix(files):
    parts = []
    for p in files:
        # 若暫存檔或隱藏檔，跳過（可依情況調整）
        if os.path.basename(p).startswith('.') or p.endswith('.tmp'):
            continue
        df = safe_read_csv(p)
        if df is None:
            # 讀檔失敗，跳過 (可能正在寫入)
            continue
        if 'process' not in df.columns:
            continue
        melted = df.melt(id_vars=['process'], var_name='timestamp', value_name='vsz')
        melted['timestamp'] = pd.to_datetime(melted['timestamp'], errors='coerce')
        melted['vsz'] = pd.to_numeric(melted['vsz'], errors='coerce')
        melted = melted.dropna(subset=['timestamp','vsz'])
        base = os.path.splitext(os.path.basename(p))[0]
        melted['process_pref'] = base + ' - ' + melted['process'].astype(str)
        melted['source_file'] = os.path.basename(p)
        if not melted.empty:
            parts.append(melted)
    if not parts:
        return pd.DataFrame(columns=['process','timestamp','vsz','process_pref','source_file'])
    combined = pd.concat(parts, ignore_index=True)
    return combined

def make_figure(df, selected):
    fig = go.Figure()
    if df.empty or not selected:
        fig.update_layout(title="沒有資料或未選擇任何 process",
                          xaxis_title="時間", yaxis_title="VSZ")
        return fig
    for name in selected:
        g = df[df['process_pref'] == name].sort_values('timestamp')
        if g.empty:
            continue
        fig.add_trace(go.Scatter(x=g['timestamp'], y=g['vsz'],
                                 mode='lines+markers', name=name,
                                 hovertemplate='%{x}<br>%{y}<extra>' + name + '</extra>'))
    fig.update_layout(title="VSZ 時間折線圖",
                      xaxis_title="時間", yaxis_title="VSZ",
                      xaxis=dict(type='date'),
                      hovermode="closest")
    return fig

def df_to_json(df):
    # 使用 orient=split 比較好在前端還原
    return df.to_json(date_format='iso', orient='split')

def json_to_df(j):
    return pd.read_json(j, orient='split')

def atomic_write_csv(df, path):
    # 先寫到 temp 檔，再用 os.replace 做原子替換
    tmp_dir = os.path.dirname(path) or '.'
    fd, tmp_path = tempfile.mkstemp(prefix='tmp_vsz_', dir=tmp_dir, text=True)
    os.close(fd)
    try:
        df.to_csv(tmp_path, index=False)
        os.replace(tmp_path, path)  # atomic on modern OS
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass

# ---------- 建置 Dash App ----------
def build_app(initial_df, interval_seconds=5, output_dir='.'):
    app = dash.Dash(__name__)
    server = app.server  # for waitress

    all_proc = sorted(initial_df['process_pref'].unique().tolist())
    default_selected = all_proc.copy()

    app.layout = html.Div([
        html.H3("VSZ 多檔案互動檢視（自動更新）"),
        html.Div([
            html.Div([
                html.Button("全選", id="select-all", n_clicks=0, style={'marginRight':'6px'}),
                html.Button("清除", id="clear-all", n_clicks=0),
                html.Br(), html.Br(),
                html.Label("選擇要顯示的 process:"),
                dcc.Checklist(id='proc-checklist',
                              options=[{'label': p, 'value': p} for p in all_proc],
                              value=default_selected,
                              inputStyle={"margin-right": "6px", "margin-left": "10px"},
                              style={'height':'60vh','overflowY':'auto','display':'block','width':'100%'}),
                html.Br(),
                html.Button("匯出篩選後 CSV", id="export-csv", n_clicks=0),
                html.Div(id='export-msg', style={'marginTop':'8px','color':'green'}),
                html.Br(),
                html.Button("手動重新整理", id='manual-refresh', n_clicks=0),
                html.Div(id='last-updated', style={'marginTop':'8px'})
            ], style={'flex':'25%', 'minWidth':'260px', 'padding':'10px','borderRight':'1px solid #ddd'}),
            html.Div([
                dcc.Graph(id='vsz-graph', style={'height':'80vh'}),
            ], style={'flex':'75%', 'padding':'10px'})
        ], style={'display':'flex','flexDirection':'row'}),
        # 儲存資料與自動更新 interval
        dcc.Store(id='data-store', data=df_to_json(initial_df)),
        dcc.Interval(id='interval', interval=interval_seconds*1000, n_intervals=0)
    ])

    # 全選 / 清除
    @app.callback(Output('proc-checklist', 'value'),
                  Input('select-all', 'n_clicks'),
                  Input('clear-all', 'n_clicks'),
                  State('proc-checklist', 'value'),
                  prevent_initial_call=True)
    def select_clear(all_clicks, clear_clicks, current):
        ctx = dash.callback_context
        if not ctx.triggered:
            raise dash.exceptions.PreventUpdate
        btn = ctx.triggered[0]['prop_id'].split('.')[0]
        if btn == 'select-all':
            return all_proc
        else:
            return []

    # Interval 或手動觸發 -> 重新從磁碟讀取資料
    @app.callback(Output('data-store', 'data'),
                  Output('last-updated', 'children'),
                  Input('interval', 'n_intervals'),
                  Input('manual-refresh', 'n_clicks'),
                  State('data-store', 'data'),
                  prevent_initial_call=False)
    def refresh_data(n_intervals, manual_clicks, current_data):
        # 為避免頻繁 I/O，可考慮加入時間檢查 (例如最少間隔)
        files = expand_files(args.files_glob)
        df = load_and_prefix(files)
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        msg = f"已更新: {ts} (讀入 {len(df)} 筆記錄，來自 {len(df['source_file'].unique()) if not df.empty else 0} 檔案)"
        return df_to_json(df), msg

    # 更新圖表（依 store 與 checklist）
    @app.callback(Output('vsz-graph', 'figure'),
                  Input('data-store', 'data'),
                  Input('proc-checklist', 'value'))
    def update_graph(store_data, selected):
        df = json_to_df(store_data)
        return make_figure(df, selected)

    # 匯出篩選後 CSV（安全寫檔）
    @app.callback(Output('export-msg', 'children'),
                  Input('export-csv', 'n_clicks'),
                  State('data-store', 'data'),
                  State('proc-checklist', 'value'),
                  prevent_initial_call=True)
    def export_csv(n, store_data, selected):
        if n <= 0:
            raise dash.exceptions.PreventUpdate
        df = json_to_df(store_data)
        if selected:
            out_df = df[df['process_pref'].isin(selected)].sort_values(['process_pref','timestamp'])
        else:
            out_df = df.sort_values(['process_pref','timestamp'])
        if out_df.empty:
            return "沒有資料可匯出"
        os.makedirs(output_dir, exist_ok=True)
        out_name = os.path.join(output_dir, f"vsz_export_{datetime.now().strftime('%Y%m%d%H%M%S')}.csv")
        try:
            atomic_write_csv(out_df, out_name)
            return f"已匯出: {out_name}"
        except Exception as e:
            return f"匯出失敗: {e}"

    return app, server

# ---------- main ----------
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Dash VSZ live app')
    parser.add_argument('files', nargs='+', help='CSV 檔案或 glob (e.g. "*.csv")')
    parser.add_argument('--interval', type=int, default=5, help='自動重新讀取秒數 (預設 5)')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8050)
    parser.add_argument('--output-dir', default='exports', help='匯出 CSV 的目錄')
    args = parser.parse_args()

    # store glob arg for callback usage (輕量做法)
    build_app.args = args
    # 先載入一次
    files = expand_files(args.files)
    df0 = load_and_prefix(files)
    # 把 glob list 暫存在全域變數以供 callback 使用（或採用更好的 state 管理）
    args.files_glob = args.files

    app, server = build_app(df0, interval_seconds=args.interval, output_dir=args.output_dir)

    # 執行時，建議用 waitress（生產環境）
    from waitress import serve
    print(f"啟動服務，請用瀏覽器開啟 http://{args.host}:{args.port}")
    serve(server, host=args.host, port=args.port)