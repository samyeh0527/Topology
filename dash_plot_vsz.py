#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import glob
import os
import pandas as pd
from datetime import datetime

import dash
from dash import dcc, html, Input, Output, State
import plotly.graph_objs as go

def expand_files(args_list):
    files = []
    for a in args_list:
        m = glob.glob(a)
        if m:
            files.extend(m)
        else:
            files.append(a)
    # 去重但保留順序
    seen = set()
    out = []
    for f in files:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out

def load_and_prefix(files):
    parts = []
    for p in files:
        try:
            df = pd.read_csv(p)
        except Exception as e:
            print(f"無法讀取 {p}: {e}")
            continue
        if 'process' not in df.columns:
            print(f"{p} 沒有 process 欄，跳過")
            continue
        # 將 wide -> long
        melted = df.melt(id_vars=['process'], var_name='timestamp', value_name='vsz')
        melted['timestamp'] = pd.to_datetime(melted['timestamp'], errors='coerce')
        melted['vsz'] = pd.to_numeric(melted['vsz'], errors='coerce')
        melted = melted.dropna(subset=['timestamp', 'vsz'])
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
    # selected 為 process_pref 列表
    fig = go.Figure()
    if df.empty or not selected:
        fig.update_layout(
            title="沒有資料或未選擇任何 process",
            xaxis_title="時間",
            yaxis_title="VSZ"
        )
        return fig

    for name in selected:
        g = df[df['process_pref'] == name].sort_values('timestamp')
        if g.empty:
            continue
        fig.add_trace(go.Scatter(
            x=g['timestamp'],
            y=g['vsz'],
            mode='lines+markers',
            name=name,
            hovertemplate='%{x}<br>%{y}<extra>' + name + '</extra>'
        ))

    fig.update_layout(
        title="VSZ 時間折線圖",
        xaxis_title="時間",
        yaxis_title="VSZ",
        xaxis=dict(rangeselector=dict(buttons=list([
            dict(count=1, label="1h", step="hour", stepmode="backward"),
            dict(count=6, label="6h", step="hour", stepmode="backward"),
            dict(step="all")
        ])), type="date"),
        legend=dict(orientation="v"),
        hovermode="closest"
    )
    return fig

def build_app(df):
    app = dash.Dash(__name__)

    # 所有可選 process_pref
    all_proc = sorted(df['process_pref'].unique().tolist())
    # 預設全部選取
    default_selected = all_proc.copy()

    app.layout = html.Div([
        html.H3("VSZ 多檔案互動檢視"),
        html.Div([
            html.Div([
                html.Button("全選", id="select-all", n_clicks=0, style={'marginRight':'6px'}),
                html.Button("清除", id="clear-all", n_clicks=0),
                html.Br(), html.Br(),
                html.Label("選擇要顯示的 process:"),
                dcc.Checklist(
                    id='proc-checklist',
                    options=[{'label': p, 'value': p} for p in all_proc],
                    value=default_selected,
                    inputStyle={"margin-right": "6px", "margin-left": "10px"},
                    style={'height':'60vh','overflowY':'auto','display':'block','width':'100%'}
                ),
                html.Br(),
                html.Button("匯出篩選後 CSV", id="export-csv", n_clicks=0),
                html.Div(id='export-msg', style={'marginTop':'8px','color':'green'})
            ], style={'flex':'25%', 'minWidth':'260px', 'padding':'10px','borderRight':'1px solid #ddd'}),
            html.Div([
                dcc.Graph(id='vsz-graph', style={'height':'80vh'})
            ], style={'flex':'75%', 'padding':'10px'})
        ], style={'display':'flex','flexDirection':'row'})
    ])

    # 按全選/清除
    @app.callback(
        Output('proc-checklist', 'value'),
        Input('select-all', 'n_clicks'),
        Input('clear-all', 'n_clicks'),
        State('proc-checklist', 'value'),
        prevent_initial_call=True
    )
    def select_clear(all_clicks, clear_clicks, current):
        ctx = dash.callback_context
        if not ctx.triggered:
            raise dash.exceptions.PreventUpdate
        btn = ctx.triggered[0]['prop_id'].split('.')[0]
        if btn == 'select-all':
            return all_proc
        else:
            return []

    # 更新圖表
    @app.callback(
        Output('vsz-graph', 'figure'),
        Input('proc-checklist', 'value')
    )
    def update_graph(selected):
        return make_figure(df, selected)

    # 匯出 CSV（只匯出目前 checklist 選取的 process）
    @app.callback(
        Output('export-msg', 'children'),
        Input('export-csv', 'n_clicks'),
        State('proc-checklist', 'value'),
        prevent_initial_call=True
    )
    def export_csv(n, selected):
        if n <= 0:
            raise dash.exceptions.PreventUpdate
        if not selected:
            return "未選擇任何 process，未匯出"
        out_df = df[df['process_pref'].isin(selected)].sort_values(['process_pref','timestamp'])
        out_name = f"vsz_export_{datetime.now().strftime('%Y%m%d%H%M%S')}.csv"
        out_df.to_csv(out_name, index=False)
        return f"已匯出 {out_name}（包含 {len(selected)} 個 process）"

    return app

def main():
    parser = argparse.ArgumentParser(description='啟動 Dash 網頁來互動檢視多個 CSV 的 VSZ')
    parser.add_argument('files', nargs='+', help='CSV 檔案或 glob 模式，例如 "*.csv"')
    parser.add_argument('--host', default='127.0.0.1', help='Dash host')
    parser.add_argument('--port', type=int, default=8050, help='Dash port')
    args = parser.parse_args()

    files = expand_files(args.files)
    if not files:
        print("未找到檔案")
        return
    df = load_and_prefix(files)
    if df.empty:
        print("沒有可繪製的資料")
        return

    app = build_app(df)
    print(f"啟動 app，請在瀏覽器開啟 http://{args.host}:{args.port}")
    # 兼容舊版與新版 Dash
    if hasattr(app, 'run'):
        # 新版 Dash 使用 app.run(...)
        app.run(host=args.host, port=args.port, debug=False)
    else:
        # 舊版保留 app.run_server(...)
        app.run_server(host=args.host, port=args.port, debug=False)

if __name__ == '__main__':
    main()