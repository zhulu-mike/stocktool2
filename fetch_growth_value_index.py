# coding=utf-8
"""
拉取国证指数 980080(成长100) 与 980081(价值100) 的全部日K线数据，
计算 成长100/价值100 的比值曲线并保存到 stocks/growth_value_ratio.json，
供 web/growth_value.html 成长价值比页面使用。

数据来源：国证指数官网行情接口
http://www.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat
（原 hq.cnindex.com.cn 域名已停止解析，改用 www 主机，接口路径与返回格式不变）
"""
import json
import os
import time
from datetime import datetime

import requests

# 指数代码与名称（国证指数）
GROWTH_CODE = '980080'   # 成长100
VALUE_CODE = '980081'    # 价值100

# 国证指数官网行情接口
INDEX_DAILY_URL = 'http://www.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat'

# 数据保存路径
OUT_FILE = 'stocks/growth_value_ratio.json'

_session = requests.Session()
_session.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})


def _fetch_index_daily(code, start_date='2000-01-01', end_date=None):
    """拉取指定国证指数的日线数据，返回 {日期: 收盘点位} 字典"""
    if end_date is None:
        end_date = datetime.now().strftime('%Y-%m-%d')
    params = {
        'indexCode': code,
        'startDate': start_date,
        'endDate': end_date,
        'frequency': 'day',
    }
    # 国证接口偶发读超时，重试几次
    last_error = None
    for attempt in range(3):
        try:
            r = _session.get(INDEX_DAILY_URL, params=params, timeout=30)
            r.raise_for_status()
            break
        except Exception as e:
            last_error = e
            print(f'国证接口请求失败({attempt + 1}/3) {code}: {e}')
            time.sleep(5)
    else:
        raise last_error
    data_json = r.json()
    rows = (data_json.get('data') or {}).get('data') or []
    # 返回行格式: [日期, 收盘点位, 最高, 开盘, 最低, 收盘, 涨跌, 涨跌幅, 成交额, 成交量, _]
    closes = {}
    for row in rows:
        date = row[0]
        close = row[5]
        if date and close is not None:
            closes[date] = float(close)
    return closes


def fetch_growth_value_ratio():
    """拉取两个指数全量日线，计算比值并保存 JSON。

    返回 True 表示本地文件已是最新（含今日数据），False 表示源站尚未发布今日数据、未覆盖旧文件。
    """
    growth = _fetch_index_daily(GROWTH_CODE)
    value = _fetch_index_daily(VALUE_CODE)
    print(f'{GROWTH_CODE} 成长100: {len(growth)} 条, {VALUE_CODE} 价值100: {len(value)} 条')

    # 取两个指数共有的交易日，按日期升序
    common_dates = sorted(set(growth) & set(value))
    if not common_dates:
        print('无共有交易日数据，未保存')
        return False

    # 源站当日日线发布较晚（18点时常未发布），未拿到今日数据时不覆盖本地已有文件
    today = datetime.now().strftime('%Y-%m-%d')
    if common_dates[-1] < today and os.path.exists(OUT_FILE):
        print(f'源数据最新日期 {common_dates[-1]} 早于今日 {today}，保留本地文件不覆盖')
        return False

    result = {
        'updated': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'growth_code': GROWTH_CODE,
        'growth_name': '成长100',
        'value_code': VALUE_CODE,
        'value_name': '价值100',
        'dates': common_dates,
        'growth_close': [round(growth[d], 4) for d in common_dates],
        'value_close': [round(value[d], 4) for d in common_dates],
        'ratio': [round(growth[d] / value[d], 6) for d in common_dates],
    }

    os.makedirs('stocks', exist_ok=True)
    with open(OUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False)
    print(f'已保存 {len(common_dates)} 条比值数据到 {OUT_FILE}，'
          f'时间范围: {common_dates[0]} - {common_dates[-1]}，'
          f'最新比值: {result["ratio"][-1]}')
    return True


if __name__ == '__main__':
    fetch_growth_value_ratio()
