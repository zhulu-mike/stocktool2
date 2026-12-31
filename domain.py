# coding=utf-8
from __future__ import print_function, absolute_import
import os
import json
import time
import random
import subprocess
import sys

import pandas as pd
from gm.api import *
import requests
import json
import os
from bs4 import BeautifulSoup
import fund_data_processor
import stock_announce_info
import stock_base_info
import stock_announce_processor
import stock_price_processor
from openpyxl import load_workbook
import datetime
from openpyxl.workbook.defined_name import DefinedName
import matplotlib.pyplot as plt
import mplcursors
import numpy as np
import sys
import getopt
from kzz_processor import fetch_all_convert_bonds
from fetch_stock_base_info import FetchStockBaseInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from fetch_all_a_stocks import FetchAllAStocks
from fetch_growth_value_index import fetch_growth_value_ratio
from file_utils import KZZ_PATH, save_json_atomic


#获取新三板股票列表
all_stocks_url = "https://push2.eastmoney.com/api/qt/clist/get?ut=c964af255f56da290419b605978b89db&fltt=1&invt=2&np=1&pn=$PAGE_NUM$&pz=$PAGE_SIZE$&fid=f12&po=1&fs=m%3A0%2Bt%3A81%2Bs%3A!2048&fields=f1%2Cf2%2Cf3%2Cf4%2Cf5%2Cf6%2Cf9%2Cf12%2Cf13%2Cf14%2Cf15%2Cf16%2Cf17%2Cf18%2Cf20%2Cf111%2Cf152%2Cf324&cb=&_=1757771181814"
all_file = "all.json"
root_dir = "stocks/"
base_dir = "base/"
announce_dir = "announce/"
all_a_file = "all_a.json"
all_stocks = {}
all_a_stocks = []
a_stock_base = {}
#获取股票的基本信息
stock_info_url = "https://xinsanban.eastmoney.com/F10/CompanyInfo/Introduction/$CODE$.html"
#获取股票的财务数据
stock_finance_url = "https://datacenter.eastmoney.com/securities/api/data/get?type=RPT_F10_FINANCE_MAINFINADATA&sty=APP_F10_MAINFINADATA&quoteColumns=&filter=(SECUCODE%3D%22$STOCK_CODE$%22)&p=1&ps=200&sr=-1&st=REPORT_DATE&source=HSF10&client=PC&v=022747256953180262"
#获取某个基金的历史净值
fund_net_value_url = "https://api.fund.eastmoney.com/f10/lsjz?callback=&fundCode=$FUND$&pageIndex=$PAGE$&pageSize=20&startDate=$START$&endDate=&_=1760357946011"


if sys.argv[1:] and sys.argv[1:][0].find("--")<0:
    arg_flag = int(sys.argv[1:][0]) if len(sys.argv) > 1 else -1
else:
    arg_flag = -1

# 策略中必须有init方法
def doinit(context):
    update_flag = False
    load_local_all()
    #update_flag = load_remote_all()
    if update_flag:
        updateAll()
    #UpdateBaseInfo()
    #fund_p = fund_data_processor.FundDataProcessor(fund_net_value_url)
    #fund_p.process()
    loadAllA()
    global a_stock_base
    a_stock_base = load_stock_A_base()
    context.stock_announce_processor = stock_announce_processor.StockAnnounceProcessor(root_dir, announce_dir)
    #context.stock_announce_processor.load_all_announcements()
    update_ann=0
    if update_ann == 1:
        context.stock_announce_processor.UpdateAllStockAnnounce(all_a_stocks, True)
        return
    #searchHaveChangeMainFolder()
    #searchChongZheng("2024-01-01", "2024-12-31")
    #return
    context.stock_price_processor = stock_price_processor.StockPirceProcessor()
    flag = context.flag
    print("flag=", flag)
    need_cz = True
    need_daily = False
    need_tuishi = False
    next_year = 1
    count = 6
    start_year = 2025
    today_str = datetime.datetime.now().strftime("%Y-%m-%d")
    if flag ==0:
        pass
    elif flag==1:
        for i in range(count):
            searcReallyTuiShiProxy(context, start_year+i, need_cz=need_cz, 
                                   need_daily=need_daily,
                                   need_tuishi=need_tuishi,
                                   price_end=str(start_year+i+next_year)+"-04-30",
                                   price_start=str(start_year+i+next_year)+"-01-01")
    elif flag==2:
        for i in range(count):
            searcReallyTuiShiProxy(context, start_year+i, need_cz=need_cz, 
                                   need_daily=need_daily,
                                   need_tuishi=need_tuishi,
                                   price_end=str(start_year+i+next_year)+"-12-31",
                                   price_start=None)
    elif flag==3:
        searcTuiShiProxy(context,2024)
    elif flag==4:
        for i in range(count):
            searcCZProxy(context, start_year+i, need_daily=need_daily)
    elif flag==5:
        for i in range(count):
            searcOther2Proxy(context, start_year+i)
    elif flag==6:
        searchWPG()
    elif flag==7:
        kzzzg()
    elif flag==8:
        calculate_price_profit("2024-09-20", "2026-03-20")
    elif flag==9:
        etfFill()
    elif flag==10:
        time_orders = [
            [
                ["2021-02-18", "2021-03-09", "牛中杀跌"],
                ["2021-03-09", "2021-12-10", "牛中反弹"],
            ],
            [
                ["2021-02-22", "2021-03-10", "牛中杀跌2"],
                ["2021-03-10", "2021-04-08", "牛中反弹" ],
                ["2021-03-10", "2021-07-13", "牛中反弹" ],
            ],
            [
                ["2021-09-15", "2021-10-12", "牛尾杀跌"],
                ["2021-10-12", "2021-11-30", "牛尾反弹"],
            ],
            [
                ["2021-12-10", "2022-01-28", "牛转熊首次杀跌"],
                ["2022-01-28", "2022-02-18", "首杀反弹"],
            ],
            [
                ["2022-03-02", "2022-03-15", "牛转熊二次杀跌"],
                ["2022-03-15", "2022-03-22", "二杀反弹"],
            ],
            [
                ["2022-03-22", "2022-04-26", "牛转熊三次杀跌"],
                ["2022-04-26", "2022-06-27", "三杀反弹"],
            ],
            [
                ["2022-06-27", "2022-10-11", "牛转熊四次杀跌"],
                ["2022-10-11", "2022-10-17", "四杀反弹"],
            ],
            [
                ["2022-10-17", "2022-10-31", "牛转熊五次杀跌"],
                ["2022-10-31", "2022-12-05", "五杀反弹"],
            ],
            [
                ["2024-01-03", "2024-01-22", "熊尾一杀"],
                ["2024-01-22", "2024-01-25", "熊尾一杀反弹"],
            ],
            [
                ["2024-01-25", "2024-02-05", "熊尾二杀"],
                ["2024-02-05", "2024-02-22", "熊尾二杀反弹"],
            ],
            [
                ["2024-12-30", "2025-01-13", "牛中调整1"],
                ["2025-01-13", "2025-02-27", "反弹"],
            ],
            [
                ["2025-11-13", "2025-11-24", "牛中调整1-2"],
                ["2025-11-24", "2025-12-08", "反弹"],
            ],
            [
                ["2026-01-28", "2026-02-02", "牛中调整2"],
                ["2026-02-02", "2026-03-02", "反弹"],
            ],
            [
                ["2026-03-02", "2026-03-23", "牛中调整3"],
                ["2026-03-23", "2026-04-22", "反弹"],
            ],
            [
                ["2026-03-11", "2026-03-23", "牛中调整3"],
                ["2026-03-23", "2026-04-22", "反弹"],
                ["2026-03-23", "2026-05-22", "反弹"],
                ["2026-03-23", "2026-06-11", "反弹"],
                ["2026-03-23", "2026-06-26", "反弹"],
            ],
            [
                ["2026-05-13", "2026-06-11", "牛中调整4"],
                ["2026-06-11", "2026-06-12", "牛中调整4"],
            ],
            [
                ["2024-09-23", "2026-06-11", "牛中调整4"],
                ["2026-06-11", "2026-06-12", "牛中调整4"],
            ]
        ]
        group_range = [-50, -40, -30, -25, -20, -10, 0, 20, 50, 100, 200, 100000]
        calculate_market_profit(time_orders, group_range, flag)
    elif flag==11:
        time_orders = [
            [
                ["2025-12-16", "2025-12-17", "反弹首日"],
                ["2025-12-17", "2025-12-31", "反弹后续"],
            ],
            [
                ["2025-12-16", "2025-12-31", "反弹区间"],
            ],
            [
                ["2026-03-23", "2026-03-24", "反弹首日"],
                ["2026-03-24", "2026-04-22", "反弹后续"],
                ["2026-03-23", "2026-04-22", "带止损反弹", True],
            ],
            [
                ["2026-04-01", "2026-04-30", "反弹区间"],
            ],
        ]
        group_range = [-10,-5,0,1.7,3,5,8,10,40]
        calculate_market_profit(time_orders, group_range, flag)
    elif flag==12:
        time_orders = [
            [
                ["2019-01-04", "2022-01-28", "牛转熊首次杀跌"],
                ["2022-01-28", "2022-02-18", "首杀反弹"],
            ],
            [
                ["2019-01-04", "2022-03-15", "牛转熊二次杀跌"],
                ["2022-03-15", "2022-03-22", "二杀反弹"],
            ],
            [
                ["2019-01-04", "2022-04-26", "牛转熊三次杀跌"],
                ["2022-04-26", "2022-06-27", "三杀反弹"],
            ],
            [
                ["2019-01-04", "2022-10-11", "牛转熊四次杀跌"],
                ["2022-10-11", "2022-10-17", "四杀反弹"],
            ],
            [
                ["2019-01-04", "2022-10-31", "牛转熊五次杀跌"],
                ["2022-10-31", "2022-12-05", "五杀反弹"],
            ],
            [
                ["2019-01-04", "2024-01-22", "熊尾一杀"],
                ["2024-01-22", "2024-01-25", "熊尾一杀反弹"],
            ],
            [
                ["2019-01-04", "2024-02-05", "熊尾二杀"],
                ["2024-02-05", "2024-02-22", "熊尾二杀反弹"],
            ],
            [
                ["2024-09-24", "2025-01-13", "牛中调整"],
                ["2025-01-13", "2025-02-27", "反弹"],
            ],
            [
                ["2026-03-02", "2026-03-23", "牛中调整"],
                ["2026-03-23", "2026-04-22", "反弹"],
            ],
        ]
        group_range = [-80, -70,-60,-50, -40, -30, -20, 0, 20, 50, 100, 200, 100000]
        calculate_market_profit(time_orders, group_range, flag)
    elif flag==13:
        time_orders = [
            [
                ["2022-01-28", "2022-02-18", "首杀反弹","2021-12-10", "2022-01-28"],
            ],
            [
                ["2022-03-15", "2022-03-22", "二杀反弹","2022-03-02", "2022-03-15"],
            ],
            [
                ["2022-04-26", "2022-06-27", "三杀反弹","2022-03-22", "2022-04-26"],
            ],
            [
                ["2022-10-11", "2022-10-17", "四杀反弹","2022-06-27", "2022-10-11"],
            ],
            [
                ["2022-10-31", "2022-12-05", "五杀反弹","2022-10-17", "2022-10-31"],
            ],
            [
                ["2024-01-22", "2024-01-25", "熊尾一杀反弹","2024-01-03", "2024-01-22"],
            ],
            [
                ["2024-02-05", "2024-02-22", "熊尾二杀反弹","2024-01-25", "2024-02-05"],
            ],
            [
                ["2025-01-13", "2025-02-27", "反弹","2024-12-30", "2025-01-13"],
            ],
            [
                ["2026-03-23", "2026-04-22", "反弹","2026-03-11", "2026-03-23"],
            ],
        ]
        group_range = [-50, -40, -30, -20, 0, 5, 10, 15, 20, 25, 30, 50, 100, 200, 100000]
        calculate_market_profit(time_orders, group_range, flag)
    elif flag==14:
        stat_mv_distribution()
    elif flag==20:
        time_orders = [
            ["2024-09-23", "2024-10-08", "第一波"],
            ["2024-10-08", "2025-04-07", "第一波横盘"],
            ["2025-04-07", "2025-08-25", "第二波"],
            ["2025-08-25", "2025-12-16", "第二波横盘"],
            ["2025-12-16", "2026-01-12", "第三波"],
            ["2026-01-12", "2026-03-12", "第三波横盘"],
            ["2026-03-12", "2026-03-23", "第三波下跌"],
            ["2026-03-23", "2026-04-30", "第四波"],

        ]
        calculate_etf_profit(time_orders)
    elif flag==21:
        start_date = "2026-03-31"
        end_date = "2026-04-30"
        plot_etf_cumulative_profit(start_date, end_date)
    elif flag==22:
        start_date = "2026-06-01"
        end_date = "2026-09-02"
        plot_etf_cumulative_profit(start_date, end_date)
    elif flag==23:
        fetch_all_convert_bonds()
    elif flag==100:
        output = fetch_all_convert_bonds()
        print(output)
    elif flag==2025:
        time_orders = [
            [
                ["2026-07-01", "2026-07-21", "牛市全段"],
                ["2026-07-21", today_str, "牛市后期"],
            ],
            [
                ["2024-09-23", "2026-06-30", "牛市全段"],
                ["2026-11-13", "2026-11-16", "牛市后期"],
                ["2026-06-30", today_str, "牛市后期"],
                ["2026-07-31", today_str, "科技反弹"],
            ],
            [
                ["2024-09-23", today_str, "牛市全段"]
            ],
            [
                ["2026-03-23", "2026-06-10", "牛市后段"]
            ],
            [
                ["2024-09-23", "2025-11-11", "牛市前半段"],
                ["2025-11-11", "2025-12-16", "牛市中期调整"],
                ["2025-12-16", "2026-03-02", "调整后反弹"],
                ["2026-03-02", "2026-03-23", "新高后调整"],
                ["2026-03-23", "2026-06-05", "反弹"],
                ["2025-11-11", "2026-06-05", "牛市后期"],
            ],
            [
                ["2024-09-23", "2025-08-25", "牛市前半段"],
                ["2025-08-25", "2026-06-29", "牛市后期"],
            ],
            [
                ["2024-09-23", "2025-09-01", "牛市前期"],
            ],
            [
                ["2025-09-01", "2026-06-05", "牛市后期"],
            ],
            [
                ["2025-09-01", "2025-12-17", "牛市中期横盘"],
            ],
            [
                ["2025-12-16", "2025-12-31", "年末上升成交量持平"],
            ],
            [
                ["2025-12-31", "2026-01-12", "年末上升2成交量放大"],
            ],
            [
                ["2026-01-12", "2026-02-26", "年末上升后横盘"],
            ]
        ]
        group_range = [-50, -40, -30, -20, 0, 20, 50, 100, 200, 500, 1000, 100000]
        calculate_market_profit(time_orders, group_range, flag=flag)
    elif flag==1002025:
        calculate_market_profit_by_day(start_date="2024-09-23")
    elif flag==1002026:
        calculate_market_profit_by_day(start_date="2025-12-31")
    elif flag==1002019:
        calculate_market_profit_by_day(start_date="2019-01-03", end_date="2021-12-10")
        calculate_market_profit_by_day("2020-08-03", "2021-12-10")
    elif flag==2021:
        time_orders = [
            [
                ["2021-12-10","2022-08-18","见顶到反弹顶"]
            ],
            [
                ["2021-02-18", "2021-03-09", "抱团瓦解"],
                ["2021-03-09", "2021-12-10", "普涨"],
            ],
            [
                ["2019-01-03", "2021-02-18", "牛市全段"],
                ["2021-02-18", "2021-03-09", "抱团瓦解"],
                ["2021-02-18", "2021-12-10", "牛市后半段"],
            ],
            [
                ["2019-01-03", "2021-12-10", "牛市全段"],
                ["2021-12-10", "2022-04-26", "杀跌"],
                ["2022-04-26", "2022-07-04", "反弹"],
            ],
            [
                ["2021-02-18", "2021-12-10", "牛市后半段"],
            ],
            [
                ["2019-01-03", "2021-12-10", "牛市全段"],
            ],
            [
                ["2019-01-03", "2021-02-18", "牛市前半段"],
                ["2021-02-19", "2021-02-22", "大杀"],
                ["2021-02-22", "2021-02-26", "大杀2"],
                ["2021-02-26", "2021-03-05", "大杀3"],
                ["2021-03-05", "2021-03-08", "大杀4"],
                ["2021-02-18", "2021-03-09", "牛市顶部下杀"],
                ["2021-03-09", "2021-12-10", "牛市后半段横盘"],
                ["2021-12-10", "2022-03-15", "牛转熊杀跌"],
                ["2022-03-15", "2022-04-26", "牛转熊再杀跌"],
                ["2021-02-18", "2022-04-26", "分化结束到杀跌结束"],
                ["2022-04-26", "2022-07-04", "反弹"],
                ["2022-07-04", "2022-10-31", "反弹后的下杀"],
                ["2022-10-31", "2022-12-30", "再次反弹"],
                ["2021-12-31", "2022-12-30", "2022年"],
                ["2022-12-30", "2023-12-29", "熊市横盘"],
                ["2023-12-29", "2024-02-05", "熊市后期加速杀跌"],
                ["2024-02-05", "2024-03-19", "熊市反弹"],
                ["2021-12-10", "2024-02-02", "牛市结束后全"],
            ],
            [
                ["2019-01-03", "2021-12-10", "牛市全段"],
                ["2021-12-10", "2022-03-15", "牛转熊杀跌"],
                ["2022-03-15", "2022-04-26", "牛转熊再杀跌"],
                ["2022-04-26", "2022-07-04", "反弹"],
                ["2022-07-04", "2022-10-31", "反弹后的下杀"],
                ["2022-10-31", "2022-12-30", "再次反弹"],
                ["2022-12-30", "2023-12-29", "熊市横盘"],
                ["2023-12-29", "2024-02-05", "熊市后期加速杀跌"],
                ["2024-02-05", "2024-03-19", "熊市反弹"],
                ["2021-12-10", "2023-12-29", "牛市结束后全1"],
                ["2021-12-10", "2024-02-02", "牛市结束后全"],
                ["2024-02-02", "2026-05-22", "下轮牛市"],
            ]
        ]
        calculate_market_profit(time_orders, flag=flag)
    elif flag==2020:
        time_orders = [
            [
                ["2019-01-03", "2020-07-13", "牛市前半段"],
                ["2020-07-13", "2020-12-29", "牛市中间调整"],
                ["2020-12-29", "2021-02-18", "牛市中途新高"],
                ["2021-02-18", "2021-03-09", "牛市新高后杀跌"],
                ["2021-03-09", "2021-12-10", "牛市后半段横盘"],
                ["2021-12-10", "2022-03-15", "牛转熊杀跌"],
                ["2022-03-15", "2022-04-26", "牛转熊再杀跌"],
                ["2022-04-26", "2022-07-04", "反弹"],
                ["2022-07-04", "2022-10-31", "反弹后的下杀"],
                ["2022-10-31", "2022-12-30", "再次反弹"],
                ["2022-12-30", "2023-12-29", "熊市横盘"],
                ["2023-12-29", "2024-02-05", "熊市后期加速杀跌"],
                ["2024-02-05", "2024-03-19", "熊市反弹"],
                ["2021-12-10", "2024-02-02", "牛市结束后全"],
                ["2024-02-02", "2026-04-22", "下轮牛市"],
            ]
        ]
        calculate_market_profit(time_orders, flag=flag)
    elif flag==2016:
        time_orders = [
            [
                ["2013-01-11", "2014-07-11", "牛市早半段"],
            ],
            [
                ["2014-07-11", "2014-11-27", "牛市早半段"],
            ],
            [
                ["2014-11-27", "2015-05-30", "牛市后半段"],
            ],
        ]
        group_range = [-50, -20, 0, 20, 50, 100, 200, 300, 500, 100000]
        calculate_market_profit(time_orders, group_range, flag=flag)
    elif flag==200:
        processor = context.stock_price_processor
        stock_list = []
        #直接从2020xiadie.txt里读取股票列表，每行一个股票代码
        with open('2020xiadie.txt', 'r') as file:
            for line in file:
                stock_list.append(line.strip())
        # 打印股票列表
        print(f"读取到{len(stock_list)}只股票")
        processor.get_stocks_by_listed_year(stock_list)
        #现在继续读取all_base.json，统计这些股票所属的一级行业和二级行业。
        with open('stocks/all_base.json', 'r', encoding='utf-8') as file:
            base = json.load(file)
        #先重组base，建立stock_code为key，{industry_level1: industry_level2: industryvalue}的字典
        base_dict = {item['stock_code']: {'industry_level1': item['industry_level1'], 'industry_level2': item['industry_level2'],'listed_date':item['listed_date']} for item in base}
        stock_list2 = []
        for stock_code in stock_list:
            if stock_code in base_dict and base_dict[stock_code]['listed_date'][:4] < '2019':
                stock_list2.append(stock_code)
                
               # 统计一级行业和二级行业
        level1_count = {}
        level2_count = {}
        
        for stock_code in stock_list2:
            # 确保股票代码是6位字符串
            stock_code = str(stock_code).zfill(6)
            
            if stock_code in base_dict:
                industry_info = base_dict[stock_code]
                level1 = industry_info['industry_level1']
                level2 = industry_info['industry_level2']
                
                # 统计一级行业
                if level1:
                    level1_count[level1] = level1_count.get(level1, 0) + 1
                
                # 统计二级行业
                if level2:
                    level2_count[level2] = level2_count.get(level2, 0) + 1
        
        # 按股票个数从大到小排序
        sorted_level1 = sorted(level1_count.items(), key=lambda x: x[1], reverse=True)
        sorted_level2 = sorted(level2_count.items(), key=lambda x: x[1], reverse=True)
        
        # 输出结果
        print("\n=== 一级行业分布 ===")
        for industry, count in sorted_level1:
            print(f"{industry}: {count}只")
        
        print("\n=== 二级行业分布 ===")
        for industry, count in sorted_level2:
            print(f"{industry}: {count}只")
    elif flag==201:
        processor = context.stock_price_processor
        stock_list = []
        #直接从2020xiadie.txt里读取股票列表，每行一个股票代码
        with open('2020xiadie.txt', 'r') as file:
            for line in file:
                stock_list.append(line.strip())
        processor.get_stocks_by_listed_year(stock_list)
        #现在继续读取all_base.json，统计这些股票所属的一级行业和二级行业。
        with open('stocks/all_base.json', 'r', encoding='utf-8') as file:
            base = json.load(file)
        #先重组base，建立stock_code为key，{industry_level1: industry_level2: industryvalue}的字典
        base_dict = {item['stock_code']: {'industry_level1': item['industry_level1'], 'industry_level2': item['industry_level2'],'listed_date':item['listed_date']} for item in base}
        stock_list2 = []
        for stock_code in stock_list:
            if stock_code in base_dict and base_dict[stock_code]['listed_date'][:4] < '2019':
                stock_list2.append(stock_code)
        time_orders = [
            [
                ["2021-12-11", "2022-04-26", "牛市全段"]
            ],
            [
                ["2021-12-11", "2022-12-31", "牛市全段"]
            ],
            [
                ["2021-12-11", "2023-12-31", "牛市全段"]
            ],
        ]
        group_range = [-50, -20, 0, 20, 50, 100, 200, 300, 500, 100000]
        calculate_market_profit(time_orders, group_range, flag=flag, stock_list=stock_list2)
    elif flag==202:
        processor = FetchStockBaseInfo()
        processor.process_all_stocks(force_update=False)
    elif flag==203:
        processor = context.stock_price_processor
        stock_list = []
        #直接从2020xiadie.txt里读取股票列表，每行一个股票代码
        #文件内容格式是:"11111","22222","2222"
        with open('out/2019listed.txt', 'r') as file:
            for line in file:
                # 解析文件内容，提取股票代码（格式："11111","22222","2222"）
                line = line.strip()
                # 去除引号并按逗号分割
                codes = line.replace('"', '').split(',')
                for code in codes:
                    code = code.strip()
                    if code:
                        stock_list.append(code)
        time_orders = [
            [
                ["2023-01-01", "2023-12-31", "全段"]
            ],
            [
                ["2022-01-01", "2022-12-31", "全段"]
            ],
            [
                ["2024-01-01", "2024-12-31", "全段"]
            ],
            [
                ["2025-01-01", "2025-12-31", "全段"]
            ]
        ]
        group_range = [-50, -20, 0, 20, 50, 100, 200, 300, 500, 100000]
        calculate_market_profit(time_orders, group_range, flag=flag, stock_list=stock_list)
    elif flag==1000:
        time_orders = [
            [
                ["2025-12-31", "2026-07-03", "2026年"],
            ],
            [
                ["2013-12-31", "2014-12-31", "2015年"],
            ],
            [
                ["2014-12-31", "2015-12-30", "2015年"],
            ],
            [
                ["2015-12-31", "2016-12-30", "2016年"],
            ],
            [
                ["2016-12-30", "2017-12-29", "2017年"],
            ],
            [
                ["2017-12-29", "2018-12-28", "2018年"],
            ],
            [
                ["2019-01-03", "2019-12-31", "2019年"],
            ],
            [
                ["2019-12-31", "2020-12-31", "2020年"],
            ],
            [
                ["2020-12-31", "2021-12-31", "2021年"],
            ],
            [
                ["2021-12-31", "2022-12-30", "2022年"],
            ],
            [
                ["2022-12-30", "2023-12-29", "2023年"],
            ],
            [
                ["2023-12-29", "2024-12-31", "2024年"],
            ],
            [
                ["2024-12-31", "2025-12-31", "2025年"],
            ],
        ]
        calculate_market_profit(time_orders, flag=flag)
    elif flag==1001:
        calculate_guoqing_profit(2010, 2026)
    elif flag==1002:
        time_orders = [
            [
                ["2019-01-03", "2021-12-10", "2020牛市全段"],
            ],
            [
                ["2024-09-23", today_str, "2025牛市全段"],
            ],
        ]
        calculate_market_profit(time_orders, flag=flag)
        pass
    elif flag==10000:
        download_all_a_stock_kline(stock_list=all_a_stocks)
    elif flag==10001:
        download_all_a_stock_valuation(stock_list=all_a_stocks)
    elif flag==10002:
        download_all_stock_finance_tables(stock_list=all_a_stocks, stall_exit=True)
    elif flag==1000006:
        cal_wpg_mk()
        pass
    elif flag==1000007:
        diff_dfcf_wpg()
        pass
    elif flag==55555:
        calculate_my_profit('202612')
    elif flag==666:
        calculate_attention()
    elif flag==777:
        #get_all_a(context)
        p = FetchStockBaseInfo()
        p.process_all_stocks(force_update=False)
    elif flag==22222:
        download_all_stock_balance(start_date="2010-01-01", end_date=datetime.date.today().strftime("%Y-%m-%d"))
    elif flag==22223:
        run_finance_tables_subprocess()
    elif flag==888:
        fetch_dfcf_rzrq()
    elif flag==889:
        context.stock_announce_processor.try_load_all_announcements()
        context.stock_announce_processor.UpdateAllStockAnnounce(all_a_stocks, True)
    



def ontimer_3(context):
    global all_a_stocks
    now = datetime.datetime.now().time()
    today_str = datetime.date.today().strftime('%Y%m%d')
    daily_lock_file = 'daily_lock.json'
    
    # 读取 daily_lock.json（JSON格式）
    lock_data = {}
    if os.path.exists(daily_lock_file):
        with open(daily_lock_file, 'r', encoding='utf-8') as f:
            content = f.read().strip()
            if content:
                try:
                    lock_data = json.loads(content)
                except json.JSONDecodeError:
                    # 如果不是有效JSON，视为空数据
                    lock_data = {}
    
    # 超过15点10分后执行每日数据填充逻辑
    #周末不执行
    if datetime.datetime.now().weekday() < 5 and now >= datetime.time(15, 10):
        need_execute = False
        
        # 检查 etffill 模块的日期
        etffill_date = lock_data.get('etffill', '')
        if not etffill_date or etffill_date < today_str:
            need_execute = True
        if need_execute:
            print(f"[{now}] 超过15:10，执行 etfFill()...")
            etfFill()
            get_all_a(context)
            p = FetchStockBaseInfo()
            p.process_all_stocks(force_update=False)
            # 更新 etffill 的日期
            lock_data['etffill'] = today_str
            # 写入 JSON 格式
            with open(daily_lock_file, 'w', encoding='utf-8') as f:
                json.dump(lock_data, f)
            print(f"[{now}] 已写入日期 {today_str} 到 {daily_lock_file}")
        else:
            print(f"[{now}] 今日数据已处理过，跳过")
    if datetime.datetime.now().weekday() < 5 and now >= datetime.time(18, 2):
        need_execute = False
        
        # 检查 wpg_mk 模块的日期
        wpg_mk_date = lock_data.get('wpg_mk', '')
        if not wpg_mk_date or wpg_mk_date < today_str:
            need_execute = True
        
        if need_execute:
            print(f"[{now}] 超过18:02，执行 cal_wpg_mk()...")
            cal_wpg_mk()
            calculate_attention()
            calculate_market_profit_by_day(start_date="2024-09-23")
            calculate_market_profit_by_day(start_date="2025-12-31")
            
            # 更新 wpg_mk 的日期
            lock_data['wpg_mk'] = today_str
            # 写入 JSON 格式
            with open(daily_lock_file, 'w', encoding='utf-8') as f:
                json.dump(lock_data, f)
            print(f"[{now}] 已写入日期 {today_str} 到 {daily_lock_file}")
        else:
            print(f"[{now}] 今日数据已处理过，跳过")
    # 超过18:02后增量下载K线/估值数据（独立锁，与wpg_mk任务互不影响）
    if datetime.datetime.now().weekday() < 5 and now >= datetime.time(18, 2):
        kline_date = lock_data.get('kline', '')
        if not kline_date or kline_date < today_str:
            print(f"[{now}] 执行K线/估值增量下载...")
            download_all_a_stock_kline(stock_list=all_a_stocks)
            download_all_a_stock_valuation(stock_list=all_a_stocks)
            lock_data['kline'] = today_str
            # 写入 JSON 格式
            with open(daily_lock_file, 'w', encoding='utf-8') as f:
                json.dump(lock_data, f)
            print(f"[{now}] 已写入日期 {today_str} 到 {daily_lock_file}")
        else:
            print(f"[{now}] 今日K线/估值已下载过，跳过")
    # 超过20:30后抓取成长100/价值100比值（国证官网当日日线18点时尚未发布，需等晚些）
    if datetime.datetime.now().weekday() < 5 and now >= datetime.time(20, 30):
        growth_date = lock_data.get('growth_value', '')
        if growth_date and growth_date >= today_str:
            print(f"[{now}] 今日成长价值比已更新过，跳过")
        else:
            last_try = lock_data.get('growth_value_try', '')
            try_due = True
            if last_try:
                try_dt = datetime.datetime.strptime(last_try, '%Y-%m-%d %H:%M:%S')
                try_due = (datetime.datetime.now() - try_dt).total_seconds() >= 1800
            if try_due:
                print(f"[{now}] 超过20:30，执行 fetch_growth_value_ratio()...")
                if fetch_growth_value_ratio():
                    lock_data['growth_value'] = today_str
                    print(f"[{now}] 成长价值比已更新到今日数据")
                else:
                    print(f"[{now}] 成长价值比源数据仍未更新，30分钟后重试")
                lock_data['growth_value_try'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                with open(daily_lock_file, 'w', encoding='utf-8') as f:
                    json.dump(lock_data, f)
                print(f"[{now}] 已写入日期 {today_str} 到 {daily_lock_file}")
    # 超过20:00后执行公告更新逻辑
    if datetime.datetime.now().weekday() != 5 and now >= datetime.time(20, 0):
        need_announce = False
        
        # 检查 announce 模块的日期
        announce_date = lock_data.get('announce', '')
        if not announce_date or announce_date < today_str:
            need_announce = True
        
        if need_announce:
            print(f"[{now}] 超过22:00，执行 UpdateAllStockAnnounce()...")
            context.stock_announce_processor.try_load_all_announcements()
            context.stock_announce_processor.UpdateAllStockAnnounce(all_a_stocks, True)
            # 更新 announce 的日期
            lock_data['announce'] = today_str
            # 写入 JSON 格式
            with open(daily_lock_file, 'w', encoding='utf-8') as f:
                json.dump(lock_data, f)
            print(f"[{now}] 已写入日期 {today_str} 到 {daily_lock_file}")
        else:
            print(f"[{now}] 今日公告已更新过，跳过")

        return
    if now >= datetime.time(9, 15) and now < datetime.time(15, 10):
        processor = context.stock_price_processor
        for name, update in (('可转债行情', processor.update_kzz_with_market_data),
                             ('关注收益', calculate_attention_profit)):
            try:
                update()
            except OSError as exc:
                print(f"[{now}] {name}更新失败，下次定时重试：{exc}")
def kzzzg():
    bonds = [118049,123251,123176,118063,127042,113045,123256,113575,111023,127080,127038,118062,113687,118057,118048,111012,123263,123182,118052,127071,110074,118054,123255,118055,113644,118058,113677,127070,123241,123262,113651,113646,118039,123118,118045,123245,123210,118021,111010,127055,123224,113615,113033,113052,128127,113698,113623,118006,123207,113601,110089,123254,123159,123131,113697,123252,113588,123211,118050,113695,118029,123247,123195,113042,113039,110094,118027,118013,127037,118031,118030,118009,123199,123180,123197,123158,113639,123209,127028,113593,118061,123088,118012,128136,118056,118053,123124,113056,123257,118000,113673,111016,123213,110081,118060,127089,123172,118051,110073,127039,123076,111021,123239,118043,110075,118024,113589,110095,123104,113667,127109,127084,127104,118004,123160,113672,113659,118040,113696,110092,113069,118034,110085,123235,123128,113691,110067,123236,113053,127092,123065,113699,118059,123260,113616,123064,127108,123107,113655,123246,118038,113654,118025,127067,127045,123109,113058,127066,123187,118042,127022,128137,113046,127103,118016,123061,113062,111000,123261,127061,127079,113048,113043,113051,127049,118011,123259,123215,113652,123222,111015,110090,127064,110093,127026,127040,127053,123188,113692,128142,123264,118003,111018,127056,127018,118007,123216,123119,123221,123150,127082,128101,118033,123242,113574,110086,113059,127076,123085,123146,118008,113640,118022,123108,110087,128129,113676,123173,110099,127047,123225,123157,127016,113678,123178,118041,123155,123114,113584,127025,111013,127110,123183,113605,111004,123243,128125,113049,123091,113653,118036,113656,113686,113666,113643,123054,123258,128141,123149,110098,127027,123189,127031,113649,113632,123196,123071,127085,111002,127030,113661,127090,113037,111019,127105,110070,127093,110077,127072,127054,127102,127041,113681,123059,118018,123133,128108,113054,127088,113067,123237,123194,118035,127024,113625,113671,113647,113636,123198,113633,127094,123220,113627,113693]
    symbols = []
    for bond in bonds:
        bsymbol = ""
        if bond > 120000:
            bsymbol = f'SZSE.{bond}'
        else:
            bsymbol = f'SHSE.{bond}'
        ret = get_symbol_infos(sec_type1=1030, sec_type2=103001, symbols=bsymbol)
        symbols.append(ret[0]["underlying_symbol"].split(".")[1])
    print("可转债对应的正股数量=", len(symbols), symbols)
def cal_wpg_mk(start_date="2017-01-03", end_date=None):
    if not end_date:
        end_date = datetime.datetime.now().strftime("%Y-%m-%d")
    
    output_path = "stocks/wpg_mk.json"
    
    wpg_data = {}
    last_date = None
    
    if os.path.exists(output_path):
        with open(output_path, 'r', encoding='utf-8') as f:
            wpg_data = json.load(f)
        if wpg_data:
            last_date = max(wpg_data.keys())
            print(f"已加载 {len(wpg_data)} 条历史数据，最后日期: {last_date}")
    
    datas = history(symbol="SHSE.000300", frequency='1d', start_time=start_date, end_time=end_date, fields='symbol, eob', adjust=ADJUST_POST, df=False)
    trading_days = []
    for data in datas:
        trading_days.append(data['eob'].strftime('%Y-%m-%d'))
    
    trading_days.sort()
    
    start_idx = 0
    if last_date:
        for i, day in enumerate(trading_days):
            if day > last_date:
                start_idx = i
                break
        else:
            start_idx = len(trading_days)
    
    print(f"从索引 {start_idx} 开始获取新数据")
    
    processor = stock_price_processor.StockPirceProcessor()
    new_count = 0
    
    for trade_day in trading_days[start_idx:]:
        avg_mv = processor.calculate_wpg(trade_day)
        if avg_mv:
            wpg_data[trade_day] = round(avg_mv, 2)
            new_count += 1
        
        if new_count % 30 == 0:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(wpg_data, f, ensure_ascii=False, indent=4)
            print(f"已保存 {new_count} 条新数据到 {output_path}")
    
    if new_count > 0:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(wpg_data, f, ensure_ascii=False, indent=4)
        print(f"数据已保存到 {output_path}，共新增 {new_count} 条")
    else:
        print(f"无需更新，数据已是最新")
def searchWPG():
    processor = stock_price_processor.StockPirceProcessor()
    avg1 = processor.calculate_wpg("2025-12-31")
    avg2 = processor.calculate_wpg("2026-08-10")
    print("=======2026年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = processor.calculate_wpg("2013-12-31")
    avg2 = processor.calculate_wpg("2014-12-31")
    print("=======2014年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2015-12-31")
    print("=======2015年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = processor.calculate_wpg("2016-01-04")
    avg2 = processor.calculate_wpg("2016-12-30")
    print("=======2016年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2017-12-29")
    print("=======2017年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2018-12-28")
    print("=======2018年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2019-12-31")
    print("=======2019年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2020-12-31")
    print("=======2020年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2021-12-31")
    print("=======2021年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2022-12-30")
    print("=======2022年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2023-12-29")
    print("=======2023年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2024-12-31")
    print("=======2024年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")
    avg1 = avg2
    avg2 = processor.calculate_wpg("2025-12-31")
    print("=======2025年微盘股β收益=", f"{avg2/avg1*100-100:.2f}%")

def stat_mv_distribution():
    #统计最新交易日的全市场市值分布(单位:亿元)，数据来源本地kline目录
    base_dir = "stocks/kline"
    if not os.path.exists(base_dir):
        print("kline 目录不存在:", base_dir)
        return
    #排除名字里带ST的股票
    st_codes = set()
    with open('stocks/all_base.json', 'r', encoding='utf-8') as file:
        for item in json.load(file):
            if "ST" in item.get("stock_name", ""):
                st_codes.add(item["stock_code"])
    records = []  #(code, 最后日期, 最后市值)
    for prefix in sorted(os.listdir(base_dir)):
        d = os.path.join(base_dir, prefix)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.endswith(".parquet"):
                continue
            code = fn[:-8]
            if code.startswith("9"):
                continue  #排除9开头的代码(B股/北交所)
            if code in st_codes:
                continue  #排除名字带ST的股票
            try:
                df = pd.read_parquet(os.path.join(d, fn), columns=["date", "tot_mv"])
            except Exception:
                continue
            if df.empty:
                continue
            df = df.sort_values("date")
            last = df.iloc[-1]
            if pd.isna(last["tot_mv"]):
                continue
            records.append((code, str(last["date"])[:10], last["tot_mv"]))
    if not records:
        print("无可用kline数据")
        return
    latest_date = max(r[1] for r in records)
    #只统计最新交易日有数据的股票(停牌/退市无当日数据自然剔除)
    day_mvs = [r[2] for r in records if r[1] == latest_date]
    labels = ["0-20", "20-25", "25-30", "30-35", "35-40", "40-45", "45-50",
              "50-100", "100-200", "200-500", "500-1000", "1000以上"]
    bounds = [0, 20, 25, 30, 35, 40, 45, 50, 100, 200, 500, 1000]
    counts = [0] * len(labels)
    for mv in day_mvs:
        mv_yi = mv / 100000000  #转换为亿元
        idx = int(np.searchsorted(bounds, mv_yi, side='right')) - 1
        if idx < 0:
            idx = 0
        counts[idx] += 1
    print(f"最新交易日: {latest_date}, 统计股票数: {len(day_mvs)}")
    print("分组        股票数量    累计数量")
    cum = 0
    for label, cnt in zip(labels, counts):
        cum += cnt
        print(f"{label:<12}{cnt:<12}{cum}")

def fetch_dfcf_wpg(output_path="stocks/dfcf_wpg.json"):
    # 东方财富微盘股板块(bk1158)成员，逐页抓取并提取股票代码
    wpg_url = "https://pushlogin.eastmoney.com/api/qt/clist/get?np=1&fltt=1&invt=2&cb=&fs=b%3Abk1158%2Bf%3A!50&fields=f12%2Cf13%2Cf14&fid=f3&pn=$PAGE_NUM$&pz=20&po=1&dect=1&ut=fa5fd1943c7b386f172d6893dbfba10b&_=1790669459608"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://quote.eastmoney.com/",
        "Cookie": "AUTH_FUND.EASTMONEY.COM_GSJZ=AUTH*TTJJ*TOKEN; st_nvi=SkIqvwBz3l82QtzxZjshG12fa; EMFUND1=null; EMFUND2=null; EMFUND3=null; EMFUND4=null; EMFUND5=null; EMFUND0=null; EMFUND6=09-05%2010%3A06%3A48@%23%24%u5EFA%u4FE1%u9886%u822A%u91CF%u5316%u9009%u80A1%u80A1%u7968%u578B%u53D1%u8D77A@%23%24027223; EMFUND7=09-05%2010%3A07%3A25@%23%24%u5929%u5F18%u4E0A%u8BC1%u79D1%u521B%u677F%u82AF%u7247%u6307%u6570A@%23%24027734; EMFUND8=09-05%2010%3A07%3A48@%23%24%u946B%u5143%u946B%u9009%u6052%u6CF0%u7A33%u5065%u914D%u7F6E3%u4E2A%u6708%u6301%u6709%u671F%u6DF7%u5408%28FOF%29A@%23%24026740; EMFUND9=09-05 10:10:46@#$%u521B%u4E1A%u677F%u7B97%u529BETF%u56FD%u6CF0@%23%24158055; st_si=65659534849093; nid18=0e17cb22ecf6960f4858bfd8cbdced17; nid18_create_time=1789655133276; gviem=Mco9O8nIa0z1DJP24uN-W14e0; gviem_create_time=1789655133276; has_jump_to_web=1; fullscreengg2=1; quote_lt=1; ws_login_gg=1; p_origin=https%3A%2F%2Fpassport2.eastmoney.com; st_asi=delete; mtp=1; ct=2ArbKfISCJe8GwU6mWlDDi_VK2DFH52_73iYr8TK67Oe_G_gMj8Z0CaO6wycrPFK9M_oeRUUA-I9THsr_7sZfNJ0xvFJ8RSyFvrxeY68BiYFu4RQ4yIELQxN88H5wwFnF5T7xX-d5TknXiosESRWySsgJoHYQWdBszGgyGq9aAU; ut=FobyicMgeV5FJnFT189SwF-NvM3s1TRt4j3RlON--x-8Avtz51jR3VK_ozfoP0dw1hbEbPMZk-wSq-xam5ns11b0OW-n0sEuna0dFui3j3sgpKcRUGH3dgMCesPoJvfJJn0dOZuoi3etv-WT4N2DCBwFKh3zM94mHaRXepZGjQKTbcqMhr86DaaLi2xWXRble26QASyVLx_nNDm4XC4d-xSxb0eGOu3uiAT9CnoX0diURuMPY1pIyi_RzkTg-7h86_r6EJJZ8_3Hjv8s7CvI0PcQAPmD8uO0CUyR7HQqTEUm6qKILeTeoEO3m3nuQzYtjsuFr9CX_e-_AuxJUju9BgJtyBkZRRUy; pi=3046094285466864%3Bm3046094285466864%3Briverriverriver%3BIikdl0p8X1yotHMB9cONfY1ICzkXcg8rqtS2McoqFdir7INjcviAr%2FcMy7Gc8Sw5Qj9S2DVNxxOKjNBCV%2BSuE2yAxjc%2BvApTyYgH3A8MKPNDxobWfXk6e7OcD9hsaWYxgLJxG7PoUJNS8oxzXAsQvdXcfHrGGAI1n5QvLOVwZLyclFiq%2B%2B1NPFeU0arU%2FbRj4AFtvV9B%3BK4hL5jCIDvsiqRRn6RnK0NPjSU6%2F5PRNBmqV%2FBu6uQydrrW%2Bf24uj1Eh%2FC7IZHLJcU2KXH4PL73pM6fgb2YzaP2R4uc2mmU%2FyKWJWneP8Rjf3Jrf0FNnhGkITAZwa%2Fvii363d7fTEpXqZXmKcMp3kfkY5GtvIg%3D%3D; uidal=3046094285466864riverriverriver; sid=2505195; vtpst=|; wsc_checkuser_ok=1; qgqp_b_id=9d1493e3cd6b27e7e9a2ad7b74967b8b; ws_tc_gg=1; st_pvi=60390339319309; st_sp=2025-08-25%2022%3A04%3A09; st_inirUrl=https%3A%2F%2Fwww.baidu.com%2Flink; st_sn=23; st_psi=2026093009152444-113200301321-2690245333",
    }
    session = requests.Session()
    session.headers.update(headers)

    codes = []
    seen = set()
    page_num = 1
    while True:
        url = wpg_url.replace("$PAGE_NUM$", str(page_num))
        try:
            response = session.get(url, timeout=15)
            if response.status_code != 200:
                print(f"第{page_num}页请求失败, 状态码: {response.status_code}")
                break
            data = json.loads(response.text)
        except Exception as e:
            print(f"第{page_num}页解析失败: {e}")
            return

        diff = (data.get("data") or {}).get("diff")
        if not diff:
            break
        for item in diff:
            code = item.get("f12")
            if code and code not in seen:
                seen.add(code)
                codes.append(code)
        print(f"第{page_num}页获取 {len(diff)} 只, 累计 {len(codes)} 只")
        if len(diff) < 20:
            break
        page_num += 1
        time.sleep(random.uniform(0.2, 0.3))

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(codes, f, ensure_ascii=False, indent=4)
    print(f"微盘股板块成员共 {len(codes)} 只, 已保存到 {output_path}")
    return codes

def fetch_dfcf_rzrq(output_path="stocks/dfcf_rzrq.json"):
    # 东方财富融资融券历史数据(RPTA_RZRQ_LSHJ)，逐页抓取全部记录
    rzrq_url = "https://datacenter-web.eastmoney.com/api/data/v1/get?callback=&reportName=RPTA_RZRQ_LSHJ&columns=ALL&source=WEB&sortColumns=dim_date&sortTypes=-1&pageNumber=$PAGE_NUM$&pageSize=500&filter=&p=$PAGE_NUM$&pageNo=$PAGE_NUM$&pageNum=$PAGE_NUM$&_=1793460174009"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://data.eastmoney.com/rzrq/",
        "Cookie": "AUTH_FUND.EASTMONEY.COM_GSJZ=AUTH*TTJJ*TOKEN; st_nvi=SkIqvwBz3l82QtzxZjshG12fa; EMFUND1=null; EMFUND2=null; EMFUND3=null; EMFUND4=null; EMFUND5=null; EMFUND0=null; EMFUND6=09-05%2010%3A06%3A48@%23%24%u5EFA%u4FE1%u9886%u822A%u91CF%u5316%u9009%u80A1%u80A1%u7968%u578B%u53D1%u8D77A@%23%24027223; EMFUND7=09-05%2010%3A07%3A25@%23%24%u5929%u5F18%u4E0A%u8BC1%u79D1%u521B%u677F%u82AF%u7247%u6307%u6570A@%23%24027734; EMFUND8=09-05%2010%3A07%3A48@%23%24%u946B%u5143%u946B%u9009%u6052%u6CF0%u7A33%u5065%u914D%u7F6E3%u4E2A%u6708%u6301%u6709%u671F%u6DF7%u5408%28FOF%29A@%23%24026740; EMFUND9=09-05 10:10:46@#$%u521B%u4E1A%u677F%u7B97%u529BETF%u56FD%u6CF0@%23%24158055; st_si=65659534849093; nid18=0e17cb22ecf6960f4858bfd8cbdced17; nid18_create_time=1789655133276; gviem=Mco9O8nIa0z1DJP24uN-W14e0; gviem_create_time=1789655133276; has_jump_to_web=1; fullscreengg2=1; quote_lt=1; ws_login_gg=1; p_origin=https%3A%2F%2Fpassport2.eastmoney.com; st_asi=delete; mtp=1; ct=2ArbKfISCJe8GwU6mWlDDi_VK2DFH52_73iYr8TK67Oe_G_gMj8Z0CaO6wycrPFK9M_oeRUUA-I9THsr_7sZfNJ0xvFJ8RSyFvrxeY68BiYFu4RQ4yIELQxN88H5wwFnF5T7xX-d5TknXiosESRWySsgJoHYQWdBszGgyGq9aAU; ut=FobyicMgeV5FJnFT189SwF-NvM3s1TRt4j3RlON--x-8Avtz51jR3VK_ozfoP0dw1hbEbPMZk-wSq-xam5ns11b0OW-n0sEuna0dFui3j3sgpKcRUGH3dgMCesPoJvfJJn0dOZuoi3etv-WT4N2DCBwFKh3zM94mHaRXepZGjQKTbcqMhr86DaaLi2xWXRble26QASyVLx_nNDm4XC4d-xSxb0eGOu3uiAT9CnoX0diURuMPY1pIyi_RzkTg-7h86_r6EJJZ8_3Hjv8s7CvI0PcQAPmD8uO0CUyR7HQqTEUm6qKILeTeoEO3m3nuQzYtjsuFr9CX_e-_AuxJUju9BgJtyBkZRRUy; pi=3046094285466864%3Bm3046094285466864%3Briverriverriver%3BIikdl0p8X1yotHMB9cONfY1ICzkXcg8rqtS2McoqFdir7INjcviAr%2FcMy7Gc8Sw5Qj9S2DVNxxOKjNBCV%2BSuE2yAxjc%2BvApTyYgH3A8MKPNDxobWfXk6e7OcD9hsaWYxgLJxG7PoUJNS8oxzXAsQvdXcfHrGGAI1n5QvLOVwZLyclFiq%2B%2B1NPFeU0arU%2FbRj4AFtvV9B%3BK4hL5jCIDvsiqRRn6RnK0NPjSU6%2F5PRNBmqV%2FBu6uQydrrW%2Bf24uj1Eh%2FC7IZHLJcU2KXH4PL73pM6fgb2YzaP2R4uc2mmU%2FyKWJWneP8Rjf3Jrf0FNnhGkITAZwa%2Fvii363d7fTEpXqZXmKcMp3kfkY5GtvIg%3D%3D; uidal=3046094285466864riverriverriver; sid=2505195; vtpst=|; wsc_checkuser_ok=1; qgqp_b_id=9d1493e3cd6b27e7e9a2ad7b74967b8b; ws_tc_gg=1; st_pvi=60390339319309; st_sp=2025-08-25%2022%3A04%3A09; st_inirUrl=https%3A%2F%2Fwww.baidu.com%2Flink; st_sn=23; st_psi=2026093009152444-113200301321-2690245333",
    }
    session = requests.Session()
    session.headers.update(headers)

    records = []
    page_num = 1
    total_pages = 1
    while True:
        url = rzrq_url.replace("$PAGE_NUM$", str(page_num))
        try:
            response = session.get(url, timeout=15)
            if response.status_code != 200:
                print(f"第{page_num}页请求失败, 状态码: {response.status_code}")
                break
            data = json.loads(response.text)
        except Exception as e:
            print(f"第{page_num}页解析失败: {e}")
            break

        result = data.get("result") or {}
        page_data = result.get("data") or []
        if page_num == 1:
            total_pages = result.get("pages") or 1
            print(f"融资融券历史数据共 {result.get('count')} 条, {total_pages} 页")
        if not page_data:
            break
        records.extend(page_data)
        print(f"第{page_num}/{total_pages}页获取 {len(page_data)} 条, 累计 {len(records)} 条")
        if page_num >= total_pages:
            break
        page_num += 1
        time.sleep(random.uniform(0.4, 0.8))

    if not records:
        print("未获取到融资融券数据")
        return []

    records.sort(key=lambda r: r.get("DIM_DATE") or "")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=4)
    print(f"融资融券历史数据共 {len(records)} 条, 已保存到 {output_path}")
    return records

def diff_dfcf_wpg(output_path="stocks/dfcf_wpg.json"):
    # 先读取旧的微盘股成员，再抓取最新的，比较两次的差集
    old_codes = []
    if os.path.exists(output_path):
        with open(output_path, "r", encoding="utf-8") as f:
            old_codes = json.load(f)
    old_set = set(old_codes)

    new_codes = fetch_dfcf_wpg(output_path)
    new_set = set(new_codes)

    out_codes = sorted(old_set - new_set)
    in_codes = sorted(new_set - old_set)

    print(f"轮出 {len(out_codes)} 只: {out_codes}")
    print(f"轮进 {len(in_codes)} 只: {in_codes}")
    return out_codes, in_codes

def calculate_attention():
    # 读取attention.json
    with open('stocks/attention.json', 'r', encoding='utf-8') as f:
        attention_data = json.load(f)

    # 读取base数据获取股票名称
    with open('stocks/all_base.json', 'r', encoding='utf-8') as f:
        base_data = json.load(f)
    base_dict = {item['stock_code']: item.get('stock_name', '') for item in base_data}
    # 部分宽基ETF不在all_base.json中，硬编码名称以便页面正确展示
    etf_names = {
        '510310': '沪深300',
        '510500': '中证500',
        '512100': '中证1000',
        '563300': '中证2000',
        '588000': '科创50',
        '159915': '创业板',
    }
    for code, name in etf_names.items():
        if not base_dict.get(code):
            base_dict[code] = name

    # 可转债名称从kzz/all.json补充
    if os.path.exists(KZZ_PATH):
        with open(KZZ_PATH, 'r', encoding='utf-8') as f:
            kzz_data = json.load(f)
        for bond in kzz_data:
            bond_code = str(bond.get('bond_id') or '')
            if bond_code and not base_dict.get(bond_code):
                base_dict[bond_code] = bond.get('bond_name', '')

    processor = stock_price_processor.StockPirceProcessor()

    # 只做一次遍历：按分组去重，同时建立（去重后）code -> symbol 的全局映射
    unique_by_group = {}   # group -> [codes after dedup]
    code_to_symbol = {}
    for group_name, codes in attention_data.items():
        unique_codes = list(dict.fromkeys(codes))  # 按原顺序去重（保序）
        unique_by_group[group_name] = unique_codes
        for code in unique_codes:
            if code not in code_to_symbol:
                code_to_symbol[code] = processor.get_stock_symbol(code)

    all_symbols = list(code_to_symbol.values())

    # 市值（亿元）：取本地K线最新一条 tot_mv，不做实时刷新；ETF/可转债无K线数据则为None
    tot_mv_cache = {}
    def get_latest_tot_mv(code):
        if code in tot_mv_cache:
            return tot_mv_cache[code]
        mv = None
        if len(code) == 6:
            path = os.path.join('stocks', 'kline', code[:2], f'{code}.parquet')
            if os.path.exists(path):
                try:
                    df = pd.read_parquet(path, columns=['date', 'tot_mv'])
                    df = df.sort_values('date')
                    if not df.empty and not pd.isna(df.iloc[-1]['tot_mv']):
                        mv = round(float(df.iloc[-1]['tot_mv']) / 100000000, 2)
                except Exception as e:
                    print(f"读取市值失败 {code}: {e}")
        tot_mv_cache[code] = mv
        return mv

    # 估值/财务指标：PE(TTM)、股息率(TTM)、PB(MRQ) 取本地估值数据最新一条；
    # 资产负债率取财务衍生指标最新报告期。缺失的字段为None，页面显示为空
    val_cache = {}
    def get_val_fin_fields(code):
        if code in val_cache:
            return val_cache[code]
        info = {'pe_ttm': None, 'dy_ttm': None, 'pb_mrq': None, 'debt_ratio': None}
        if len(code) == 6:
            val_path = os.path.join('stocks', 'valuation', code[:2], f'{code}.parquet')
            if os.path.exists(val_path):
                try:
                    df = pd.read_parquet(val_path, columns=['date', 'pe_ttm', 'dy_ttm', 'pb_mrq'])
                    df = df.sort_values('date')
                    if not df.empty:
                        last = df.iloc[-1]
                        for key in ('pe_ttm', 'dy_ttm', 'pb_mrq'):
                            value = last[key]
                            info[key] = None if pd.isna(value) else round(float(value), 4)
                except Exception as e:
                    print(f"读取估值数据失败 {code}: {e}")
            fin_path = os.path.join('stocks', 'finance', 'yszb', code[:2], f'{code}.parquet')
            if os.path.exists(fin_path):
                try:
                    df = pd.read_parquet(fin_path, columns=['rpt_date', 'pub_date', 'ast_liab_rate'])
                    df = df[df['ast_liab_rate'].notna()].sort_values(['rpt_date', 'pub_date'])
                    if not df.empty:
                        info['debt_ratio'] = round(float(df.iloc[-1]['ast_liab_rate']), 4)
                except Exception as e:
                    print(f"读取负债率失败 {code}: {e}")
        val_cache[code] = info
        return info

    today_str = datetime.datetime.now().strftime('%Y-%m-%d')
    bull_start_start = '2024-09-23'
    bull_start_end = '2024-10-30'

    # 第一次获取：2024-09-23 到 2024-10-30，取每个 symbol 最早一天的收盘价
    bull_start_datas = history(symbol=all_symbols, frequency='1d',
                               start_time=bull_start_start, end_time=bull_start_end,
                               fields='symbol, close, eob', adjust=ADJUST_PREV, df=False)
    bull_first_price = {}  # symbol -> close
    for data in bull_start_datas:
        sym = data['symbol']
        if sym not in bull_first_price:
            bull_first_price[sym] = data['close']

    # 2024-09-23 ~ 2024-10-30 没有数据的股票（后面才上市），再取 2024-10-30 到今天的第一条收盘价
    missing_symbols = [sym for sym in all_symbols if sym not in bull_first_price]
    if missing_symbols:
        print(f"牛市起始区间内无数据的股票数：{len(missing_symbols)}，取2024-10-30到今日第一条")
        late_datas = history(symbol=missing_symbols, frequency='1d',
                             start_time=bull_start_end, end_time=today_str,
                             fields='symbol, close, eob', adjust=ADJUST_PREV, df=False)
        for data in late_datas:
            sym = data['symbol']
            if sym not in bull_first_price:
                bull_first_price[sym] = data['close']

    # 当年起点：取今年第一个交易日的收盘价（无数据时为None）
    year_start = f'{datetime.datetime.now().year}-01-01'
    year_datas = history(symbol=all_symbols, frequency='1d',
                         start_time=year_start, end_time=today_str,
                         fields='symbol, close, eob', adjust=ADJUST_PREV, df=False)
    year_first_price = {}  # symbol -> close
    for data in year_datas:
        sym = data['symbol']
        if sym not in year_first_price:
            year_first_price[sym] = data['close']

    # 获取最近N个交易日的日期（原逻辑）
    end_date = today_str
    start_date = (datetime.datetime.now() - datetime.timedelta(days=150)).strftime('%Y-%m-%d')
    index_data = history(symbol="SHSE.000300", frequency='1d', start_time=start_date, end_time=end_date,
                         fields='eob', adjust=ADJUST_PREV, df=False)
    trading_days = sorted([d['eob'].strftime('%Y-%m-%d') for d in index_data])
    last_80_days = trading_days[-100:] if len(trading_days) >= 100 else trading_days
    fetch_start = last_80_days[0]
    fetch_end = last_80_days[-1]

    result = {}
    for group_name, unique_codes in unique_by_group.items():
        symbols = [code_to_symbol[c] for c in unique_codes]

        # 获取最近80个交易日的收盘价
        datas = history(symbol=symbols, frequency='1d', start_time=fetch_start, end_time=fetch_end,
                        fields='symbol, close, eob', adjust=ADJUST_PREV, df=False)

        # 按symbol汇总收盘价（eob升序遍历，append后自然是按时间顺序）
        price_dict = {}
        for data in datas:
            sym = data['symbol']
            if sym not in price_dict:
                price_dict[sym] = []
            price_dict[sym].append(data['close'])

        group_result = []
        for code in unique_codes:
            symbol = code_to_symbol[code]
            if symbol not in price_dict or len(price_dict[symbol]) == 0:
                continue
            prices = price_dict[symbol]
            min_price = min(prices)
            latest_price = prices[-1]
            min_change = round((latest_price - min_price) / min_price * 100, 2) if min_price else 0

            # 记录前1/2/3/4/7个交易日的收盘价（相对于最新收盘价）
            n_prices = len(prices)
            close_prev_1 = round(prices[-2], 2) if n_prices >= 2 else None
            close_prev_2 = round(prices[-3], 2) if n_prices >= 3 else None
            close_prev_3 = round(prices[-4], 2) if n_prices >= 4 else None
            close_prev_4 = round(prices[-5], 2) if n_prices >= 5 else None
            close_prev_7 = round(prices[-8], 2) if n_prices >= 8 else None

            # 预先按最新收盘价计算近N日涨跌幅（计算当日盈亏时再按当前价刷新）
            change_2d = round((latest_price - close_prev_2) / close_prev_2 * 100, 2) if close_prev_2 else None
            change_3d = round((latest_price - close_prev_3) / close_prev_3 * 100, 2) if close_prev_3 else None
            change_4d = round((latest_price - close_prev_4) / close_prev_4 * 100, 2) if close_prev_4 else None
            change_7d = round((latest_price - close_prev_7) / close_prev_7 * 100, 2) if close_prev_7 else None

            # 牛市起点相关字段
            bull_start_price = bull_first_price.get(symbol)
            if bull_start_price is not None:
                bull_start_price_r = round(bull_start_price, 2)
                bull_change = round((latest_price - bull_start_price) / bull_start_price * 100, 2)
            else:
                bull_start_price_r = None
                bull_change = None

            # 当年涨幅：最新收盘价相对今年首个交易日收盘价
            year_start_price = year_first_price.get(symbol)
            if year_start_price is not None:
                year_start_price_r = round(year_start_price, 2)
                year_change = round((latest_price - year_start_price) / year_start_price * 100, 2)
            else:
                year_start_price_r = None
                year_change = None

            # 先用当日收盘数据填充当前价与今日涨幅，隔日由calculate_attention_profit刷新
            current_price = round(latest_price, 2)
            today_change = round((latest_price - close_prev_1) / close_prev_1 * 100, 2) if close_prev_1 else None

            item = {
                "code": code,
                "name": base_dict.get(code, ''),
                "min_price": round(min_price, 2),
                "latest_price": round(latest_price, 2),
                "current_price": current_price,
                "today_change": today_change,
                "min_change": min_change,
                "bull_start_price": bull_start_price_r,
                "bull_change": bull_change,
                "close_prev_1": close_prev_1,
                "close_prev_2": close_prev_2,
                "close_prev_3": close_prev_3,
                "close_prev_4": close_prev_4,
                "close_prev_7": close_prev_7,
                "change_2d": change_2d,
                "change_3d": change_3d,
                "change_4d": change_4d,
                "change_7d": change_7d,
                "year_start_price": year_start_price_r,
                "year_change": year_change,
                "tot_mv": get_latest_tot_mv(code),
            }
            item.update(get_val_fin_fields(code))
            group_result.append(item)

        result[group_name] = group_result
        bull_count = sum(1 for r in group_result if r.get('bull_start_price') is not None)
        print(f"{group_name}: {len(group_result)}只股票，含牛市起点价格: {bull_count}只")

    # 写入文件
    save_json_atomic('stocks/attention_detail.json', result)
    print("已保存到 stocks/attention_detail.json")

def calculate_attention_profit():
    # 读取attention_detail.json
    with open('stocks/attention_detail.json', 'r', encoding='utf-8') as f:
        detail_data = json.load(f)
    
    processor = stock_price_processor.StockPirceProcessor()
    
    # 汇总所有分组的股票并去重
    all_codes = set()
    for group_data in detail_data.values():
        for item in group_data:
            all_codes.add(item['code'])
    
    # 获取所有symbol
    symbols = []
    code_to_symbol = {}
    for code in all_codes:
        symbol = processor.get_stock_symbol(code)
        code_to_symbol[code] = symbol
        symbols.append(symbol)
    
    # 调用current接口获取最新价格
    current_data = current(symbols=symbols, fields='symbol, price')
    price_info = {}
    for data in current_data:
        price_info[data['symbol']] = data['price']

    # 追加数据到原结构
    for group_name, group_data in detail_data.items():
        for item in group_data:
            symbol = code_to_symbol[item['code']]
            if symbol in price_info:
                cur_price = price_info[symbol]
                latest_price = item['latest_price']
                today_change = round((cur_price - latest_price) / latest_price * 100, 2) if latest_price else 0
                min_change = round((cur_price - item['min_price']) / item['min_price'] * 100, 2) if item['min_price'] else 0
                item['current_price'] = round(cur_price, 2)
                item['today_change'] = today_change
                item['min_change'] = min_change
                # 近N日涨跌幅：当前价相对N个交易日前的收盘价
                for n in (2, 3, 4, 7):
                    base = item.get(f'close_prev_{n}')
                    item[f'change_{n}d'] = round((cur_price - base) / base * 100, 2) if base else None
                # 当年涨幅：当前价相对今年首个交易日收盘价
                year_base = item.get('year_start_price')
                if year_base:
                    item['year_change'] = round((cur_price - year_base) / year_base * 100, 2)
            else:
                # 取不到实时价格时保留calculate_attention预填的当日数据
                pass
    
    # 保存回文件
    save_json_atomic('stocks/attention_detail.json', detail_data)
    print("已更新 stocks/attention_detail.json")

def etfFill():
    # 打开 Excel 文件
    file_path = r'D:\.goldminer3\projects\fe28bb3f-a453-11ee-b878-14755b767e75\仓位结构.xlsx'
    wb = load_workbook(file_path)
    if True:
        # ========== 原有的 ETF 涨幅写入逻辑 ==========
        with open('etf.json', 'r', encoding='utf-8') as f:
            etfs = json.load(f)
        processor = stock_price_processor.StockPirceProcessor()
        ret = processor.get_stocks_today_delta(etfs)
        
        # 获取当前日期
        today = datetime.date.today().strftime('%Y%m%d')
        
        # 写入 ETF 涨幅（原逻辑）
        sheet = wb['etf']
        for name in wb.defined_names:
            print(name, wb.defined_names[name].attr_text)
        
        # 找到当前日期对应的行（假设第一列是日期）
        row_num = None
        for row in sheet.iter_rows(min_row=1, max_col=1):
            print(row[0].value)
            if str(row[0].value) == today:
                row_num = row[0].row
                break
        
        if row_num is not None:
            # 从第二列开始依次写入涨幅
            for i, code in enumerate(etfs):
                symbol = processor.get_stock_symbol(code)
                delta = ret.get(symbol, 0)*0.01
                print(f"写入 {symbol} 的涨幅 {delta:.2%} 到 Excel {i+2}列")
                sheet.cell(row=row_num, column=i+2, value=delta)
            #attr = f"'D:\my\投资\可转债\[{today}.xls]{today}'!$C:$L"
            #name = DefinedName(
            #    name="dd",
            #    attr_text=attr  # 引用地址
            #)
            #wb.defined_names.add(name)
            print("ETF 涨幅已写入 Excel")
        else:
            print(f"未找到日期 {today} 对应的行")
        
    # ========== 新增：读取 daily_data.json 并写入收益日记 sheet ==========
    daily_data_file = 'daily_data.json'
    if os.path.exists(daily_data_file):
        with open(daily_data_file, 'r', encoding='utf-8') as f:
            daily_data = json.load(f)
        
        # 获取当前日期（格式：YYYYMMDD）
        today_date = datetime.date.today().strftime('%Y%m%d')
        
        # 切换到收益日记 sheet
        if '收益日记' in wb.sheetnames:
            sheet = wb['收益日记']
            
            # 先找到"日期"列的列号
            date_col_num = None
            for col in sheet.iter_cols(min_row=1, max_row=1):
                header_value = col[0].value
                if header_value == '日期':
                    date_col_num = col[0].column
                    break
            
            if date_col_num is None:
                print("未找到 '日期' 列")
            else:
                # 从日期列查找当前日期对应的行
                row_num = None
                for row in sheet.iter_rows(min_row=1, max_col=date_col_num):
                    cell_value = row[date_col_num - 1].value  # iter_rows 返回的是从0开始的tuple
                    if cell_value:
                        # 处理日期格式
                        if isinstance(cell_value, datetime.datetime):
                            cell_date = cell_value.strftime('%Y%m%d')
                        elif isinstance(cell_value, datetime.date):
                            cell_date = cell_value.strftime('%Y%m%d')
                        else:
                            cell_date = str(cell_value)
                        if cell_date == today_date:
                            row_num = row[0].row
                            break
            
            if row_num is not None:
                # 定义列名到数据的映射
                column_mapping = {
                    '波动率': round(daily_data.get('ETF波动率', 0), 2),
                    '可转债轮动组合': daily_data.get('可转债平均涨幅', 0),
                    '对应正股涨幅': daily_data.get('正股平均涨幅', 0),
                    'ST星等权': daily_data.get('STstar', 0),
                    'ST等权': daily_data.get('ST', 0),
                    'ST重整': daily_data.get('chongzheng', 0),
                    '上涨板块': daily_data.get('etf', '')
                }
                
                # 找到各列的列号
                col_num_map = {}
                for col in sheet.iter_cols(min_row=1, max_row=1):
                    header_value = col[0].value
                    if header_value in column_mapping:
                        col_num_map[header_value] = col[0].column
                
                # 写入数据
                for col_name, value in column_mapping.items():
                    if col_name in col_num_map:
                        col_num = col_num_map[col_name]
                        cell = sheet.cell(row=row_num, column=col_num)
                        cell.value = value
                        # 设置单元格格式为百分比，保留2位小数
                        if col_name in ['可转债轮动组合', '对应正股涨幅','ST星等权','ST等权','ST重整']:
                            cell.number_format = '0.00%'
                        elif col_name in ['波动率']:
                            cell.number_format = '0.00'
                        print(f"写入 {col_name} = {value} 到 收益日记 sheet 的第 {row_num} 行")
                    else:
                        print(f"未找到列名: {col_name}")
            else:
                print(f"未找到日期 {today_date} 对应的行")
        else:
            print("未找到 '收益日记' sheet")
    else:
        print(f"未找到 {daily_data_file} 文件")
    wb.save(file_path)
    wb.close()
    wb = load_workbook(file_path)
    bonds = fetch_all_convert_bonds()
    # 集思录限流时 fetch_all_convert_bonds 返回 None，跳过可转债数据写入，避免阻塞后续逻辑
    if bonds is None:
        print("可转债详细数据获取触发限流，本次跳过写入'全部可转债'sheet")
        wb.close()
        return
    # ========== 新增的可转债数据写入逻辑 ==========
    sheet_name = '全部可转债'
    # 如果sheet已存在，先删除
    if sheet_name in wb.sheetnames:
        del wb[sheet_name]
    
    # 重新创建sheet
    sheet = wb.create_sheet(sheet_name)
    
    # 写入表头
    headers = ['债券名称','债券代码', '股票代码', '股票名称', '转股价', '强赎价', '到期价', '下修价', 
            '转股溢价率', '剩余年限', '强赎状态', '最后交易日', '最后转股日', '剩余规模(亿)', '到期日',
            '转债最新价', '转债涨跌幅', '正股最新价', '正股涨跌幅', '现金负债比']
    sheet.append(headers)
    
    # 辅助函数：处理价格和涨跌幅的格式化
    def format_value(value, divisor=1):
        """格式化值，返回数字类型"""
        if value is None or value == '':
            return ''
        try:
            # 如果是带百分号的字符串，先去掉百分号
            if isinstance(value, str):
                value = value.replace('%', '')
            num = float(value)
            if divisor != 1:
                num = num / divisor
            return num
        except (ValueError, TypeError):
            return value
    
    # 写入数据
    for bond in bonds:
        row_data = [
            bond.get('bond_name', ''),
            bond.get('bond_id', ''),
            bond.get('stock_id', ''),
            bond.get('stock_name', ''),
            format_value(bond.get('convert_price'), 1),
            format_value(bond.get('force_redeem_price'), 1),
            format_value(bond.get('maturity_price'), 1),
            format_value(bond.get('lowering_trigger_price'), 1),
            format_value(bond.get('premium_rate'), 1),
            format_value(bond.get('year_left'), 1),
            bond.get('force_redeem_status', ''),
            bond.get('last_trade_date', ''),
            bond.get('last_convert_date', ''),
            format_value(bond.get('left_market_value', ''), 1),
            format_value(bond.get('maturity_dt', '').replace('-', ''), 1),
            format_value(bond.get('bond_price'), 1),
            format_value(bond.get('bond_change'), 1),
            format_value(bond.get('stock_price'), 1),
            format_value(bond.get('stock_change'), 1),
            bond.get('cash_debt_ratio', '') if bond.get('cash_debt_ratio') is not None
            else stock_price_processor.get_cash_debt_ratio(bond.get('stock_id')) or '',
        ]
        sheet.append(row_data)
    print(f"可转债数据已写入 Excel，共 {len(bonds)} 条记录")
    # 保存并关闭
    wb.save(file_path)
    wb.close()
    
def calculate_my_profit(file, e_date=None):
    # 解析文件名，如"202608" -> year=2026, month=8
    name = file.replace('.json', '')
    year = int(name[:4])
    month = int(name[4:6])
    file_path = os.path.join("my", f"{file}.json")
    
    # 计算上一个月
    if month == 1:
        prev_month = 12
        prev_year = year - 1
    else:
        prev_month = month - 1
        prev_year = year
    
    # 获取沪深300指数交易日，范围从上个月初到本月末
    start_date = f"{prev_year}-{prev_month:02d}-01"
    if e_date == None:
        if month == 12:
            end_date = f"{year}-12-31"
        else:
            end_date = f"{year}-{month+1:02d}-01"
    else:
        end_date = e_date
    
    datas = history(symbol="SHSE.000300", frequency='1d', start_time=start_date, end_time=end_date, fields='symbol, eob', adjust=ADJUST_POST, df=False)
    trading_days = []
    for data in datas:
        trading_days.append(data['eob'].strftime('%Y-%m-%d'))
    trading_days.sort()
    
    if len(trading_days) == 0:
        print("未获取到交易日数据")
        return
    
    # 找上个月最后一个交易日和本月最后一个交易日
    prev_month_str = f"{prev_year}-{prev_month:02d}"
    if e_date == None:
        cur_month_str = f"{year}-{month:02d}"
    else:
        cur_month_str = e_date[:7]
    
    prev_last_day = None
    cur_last_day = None
    for day in trading_days:
        if day.startswith(prev_month_str):
            prev_last_day = day
        if day.startswith(cur_month_str):
            cur_last_day = day
    
    if not prev_last_day:
        print(f"未找到{prev_month_str}的最后一个交易日")
        return
    if not cur_last_day:
        print(f"未找到{cur_month_str}的最后一个交易日")
        return
    
    print(f"上月最后交易日: {prev_last_day}, 本月最后交易日: {cur_last_day}")
    
    # 读取持仓文件
    with open(file_path, 'r', encoding='utf-8') as f:
        portfolios = json.load(f)
    
    processor = stock_price_processor.StockPirceProcessor()
    
    # 收集所有持仓组合中的股票代码
    all_codes = set()
    for holdings in portfolios.values():
        all_codes.update(holdings.keys())
    
    # 获取所有股票的symbol
    symbols = []
    code_to_symbol = {}
    for code in all_codes:
        symbol = processor.get_stock_symbol(code)
        code_to_symbol[code] = symbol
        symbols.append(symbol)
    
    # 获取两个月内的所有日线数据
    start_prices = {}
    end_prices = {}
    start_prices_none = {}
    datas = history(symbol=symbols, frequency='1d', start_time=start_date, end_time=cur_last_day, fields='symbol, close, eob', adjust=None, df=False)
    for data in datas:
        symbol = data['symbol']
        date = data['eob'].strftime('%Y-%m-%d')
        if date.startswith(prev_month_str):
            start_prices_none[symbol] = data['close']
    datas = history(symbol=symbols, frequency='1d', start_time=start_date, end_time=cur_last_day, fields='symbol, close, eob', adjust=ADJUST_PREV, df=False)
    for data in datas:
        symbol = data['symbol']
        date = data['eob'].strftime('%Y-%m-%d')
        if date.startswith(prev_month_str):
            start_prices[symbol] = data['close']
        if date.startswith(cur_month_str):
            end_prices[symbol] = data['close']
    
    # 对每个持仓组合做统计
    for portfolio_name, holdings in portfolios.items():
        print(f"\n{'='*60}")
        print(f"持仓组合: {portfolio_name}")
        print(f"{'='*60}")
        
        total_profit = 0.0
        total_start_asset = 0.0
        total_end_asset = 0.0
        profit_list = []
        for code, quantity in holdings.items():
            symbol = code_to_symbol[code]
            if symbol not in start_prices or symbol not in end_prices:
                print(f"  {code} {symbol} 数据缺失，跳过")
                continue
            start_close = start_prices[symbol]
            end_close = end_prices[symbol]
            profit = quantity * (end_close - start_close)
            total_profit += profit
            start_asset = quantity * start_prices_none[symbol]
            total_start_asset += start_asset
            total_end_asset += quantity * end_close
            profit_list.append((code, symbol, quantity, start_close, end_close, profit, start_asset))

        print(f"\n初始时间各股票资产（{prev_last_day}）：")
        start_asset_list = sorted(profit_list, key=lambda x: x[6], reverse=True)
        for code, symbol, quantity, start_close, end_close, profit, start_asset in start_asset_list:
            stock_name = a_stock_base.get(code, {}).get('stock_name', symbol)
            print(f"  {code} {stock_name}: 持仓{quantity}股, 价格{start_close:.2f}, 资产{start_asset:.2f}")

        print(f"\n盈利明细（按盈利从大到小）：")
        profit_list.sort(key=lambda x: x[5], reverse=True)
        for code, symbol, quantity, start_close, end_close, profit, start_asset in profit_list:
            stock_name = a_stock_base.get(code, {}).get('stock_name', symbol)
            print(f"  {code} {stock_name}: 持仓{quantity}股, 买入价{start_close:.2f}, 卖出价{end_close:.2f}, 盈利{profit:.2f}, 初始资产{start_asset:.2f}")
        
        print(f"\n{portfolio_name} {prev_last_day} 总资产: {total_start_asset:.2f}")
        print(f"{portfolio_name} {cur_last_day} 总资产: {total_end_asset:.2f}")
        print(f"{portfolio_name} {cur_month_str} 总盈利金额: {total_profit:.2f}")

#统计全市场股票在牛市之后的表现
def calculate_market_profit(time_orders, group_range=None, flag=None, stock_list=all_a_stocks):
    processor = stock_price_processor.StockPirceProcessor()
    outs = {}
    retss = []
    zhishu_retss = []
    zhishu = {"SHSE.000300": "沪深300","SHSE.000905": "中证500", "SHSE.000852": "中证1000"}
    zhishu_keys = list(zhishu.keys())

    # def fetch_data(time_order, i, to):
    #     """并行获取单个时间段的数据"""
    #     zhishu_ret = processor.get_stocks_during_delta(zhishu_keys, time_order[i][0], time_order[i][1])
    #     #先按照上市日期和退市日期过滤下，如果股票在上市日期之前，或者在退市日期之后，就不计算
    #     stock_list2 = []
    #     for code in stock_list:
    #         if code not in a_stock_base:
    #             continue
    #         info = a_stock_base[code]
    #         if info['listed_date'] > time_order[i][1] or info['delisted_date'] < time_order[i][0]:
    #             continue
    #         if info['delisted_date'] < time_order[i][0]:
    #             continue
    #         stock_list2.append(code)
    #     ret = processor.get_stocks_during_delta(stock_list2, time_order[i][0], time_order[i][1])
    #     return to, i, zhishu_ret, ret
    # #这里改用多线程获取数据还更慢了，不知道为什么，难道是流控了？
    # with ThreadPoolExecutor(max_workers=1) as executor:
    #     futures = []
    #     for to, time_order in enumerate(time_orders):
    #         rets = [None] * len(time_order)
    #         zhishu_rets = [None] * len(time_order)
    #         # 使用多线程并行获取数据
    #         futures.extend([executor.submit(fetch_data, time_order, i, to) for i in range(len(time_order))])
    #         retss.append(rets)
    #         zhishu_retss.append(zhishu_rets)
    #     for future in as_completed(futures):
    #         to, i, zhishu_ret, ret = future.result()
    #         print(f"to={to}, i={i}")
    #         retss[to][i] = ret
    #         zhishu_retss[to][i] = zhishu_ret

    group_agg_result = []
    for to, time_order in enumerate(time_orders):
        # rets = retss[to]
        # zhishu_rets = zhishu_retss[to]
        rets = []
        zhishu_rets = []
        for i in range(len(time_order)):
            zhishu_ret = processor.get_stocks_during_delta(zhishu_keys, time_order[i][0], time_order[i][1])
            #先按照上市日期和退市日期过滤下，如果股票在上市日期之前，或者在退市日期之后，就不计算
            stock_list2 = []
            for code in stock_list:
                if code not in a_stock_base:
                    continue
                info = a_stock_base[code]
                if info['listed_date'] > time_order[i][1] or info['delisted_date'] < time_order[i][0]:
                    continue
                if info['delisted_date'] < time_order[i][0]:
                    continue
                stock_list2.append(code)
            ret = processor.get_stocks_during_delta(stock_list2, time_order[i][0], time_order[i][1])
            rets.append(ret)
            zhishu_rets.append(zhishu_ret)
        outs = {}
        #先对第一个阶段的涨幅进行排序，分成10组，统计每组在后续阶段的表现
        group_range = [-50, -40, -30, -20, 0, 20, 50, 100, 200, 500, 1000, 100000] if group_range is None else group_range
        groups = [[] for _ in range(len(group_range))]
        for code in stock_list:
            if code not in rets[0]:
                continue
            delta = rets[0].get(code, 0)
            group = len(group_range)-1
            for i in range(len(group_range)):
                if delta < group_range[i]:
                    group = i
                    break
            groups[group].append(code)
        group_agg = [len(g) for g in groups]
        # 通过沪深300数据确认time_order[0]的最后一个有效交易日
        hs300_datas = history(symbol="SHSE.000300", frequency='1d', start_time=time_order[0][0], end_time=time_order[0][1], fields='symbol, eob', adjust=ADJUST_POST, df=False)
        hs300_days = sorted([d['eob'].strftime('%Y-%m-%d') for d in hs300_datas])
        last_trade_day = hs300_days[-1] if hs300_days else time_order[0][1]
        # 计算每个分组在最后一个有效交易日的平均市值(亿元)
        group_mv_agg = [processor.calculate_stock_mv2(g, last_trade_day) if len(g) > 0 else 0 for g in groups]
        group_agg_result.append({"st": time_order[0][0], "et": time_order[0][1], "group_agg": group_agg})
        group_by_str = time_order[0][0]+"-"+time_order[0][1]
        out_path = "out/"
        log_dir = os.path.join(out_path, f"flag{flag}") if flag is not None else out_path
        os.makedirs(log_dir, exist_ok=True)
        #把涨幅最小的股票列表写到文件里方便后面分析
        with open(os.path.join(log_dir, f'final_stocks_min{to}.txt'), 'w', encoding='utf-8') as f:
            f.write(f"涨幅小于{group_range[0]}%的股票列表:\n")
            for code in groups[0]:
                f.write(f"{code}\n")
        with open(os.path.join(log_dir, f'final_stocks_max{to}.txt'), 'w', encoding='utf-8') as f:
            f.write(f"涨幅小于{group_range[-1]}%的股票列表:\n")
            for code in groups[-1]:
                f.write(f"{code}\n")
        final_rets = []
        for i in range(0, len(rets)):

            zhishu_str = "同期沪深300涨幅{:.2f}%, 中证500涨幅{:.2f}%, 中证1000涨幅{:.2f}%".format(zhishu_rets[i].get("SHSE.000300",0), zhishu_rets[i].get("SHSE.000905",0), zhishu_rets[i].get("SHSE.000852",0))
            time_str = time_order[i][0]+"~"+time_order[i][1]+"=="+time_order[i][2]
            time_str2 = time_str+"_list"
            print("\n\n")
            if i == 0:
                 print(f"首先按{time_order[i][0]}~{time_order[i][1]}======{time_order[i][2]}阶段的涨幅表现进行分组, {zhishu_str}")
            else:
                print(f"对分组股票统计{time_order[i][0]}~{time_order[i][1]}======{time_order[i][2]}阶段的表现, {zhishu_str}")
            print("▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼▼")
            outs[time_str] = []
            outs[time_str2] = {}
            for group in range(len(groups)):
                total_profit = 0
                count = 0
                win_count = 0
                group_stock_data = []
                group_range_str = f"{group_range[group-1]}%~{group_range[group]}%" if group > 0 else f"<{group_range[group]}%"
                #groups[group]的列表拼成"222","222"这样的字符串
                outs[time_str2][group_range_str] = ",".join(groups[group])
                for code in groups[group]:
                    if code in rets[i]:
                        total_profit = total_profit + rets[i][code]
                        group_stock_data.append(rets[i][code])
                        count = count + 1
                        if rets[i][code] > 0:
                            win_count = win_count + 1
                        outs[time_str].append(f"{time_str}, 组【{group_range_str}】, {code}, {rets[i][code]:.2f}%")
                avg_profit = total_profit / count if count > 0 else 0
                win_rate = win_count / count if count > 0 else 0
                #再反向求一遍跌幅超过平均值的有多少
                beyond_count = 0
                for zdf in group_stock_data:
                    if zdf > avg_profit:
                        beyond_count = beyond_count + 1
                beyond_count_rate = beyond_count / count if count > 0 else 0
                if count > 0:
                    df = np.array(group_stock_data)
                    fenbu_str = f"10%分位={np.percentile(df, 10):.2f}, 25%分位={np.percentile(df, 25):.2f}, 40%分位={np.percentile(df, 40):.2f}, 50%分位={np.percentile(df, 50):.2f}, 60%分位={np.percentile(df, 60):.2f}, 75%分位={np.percentile(df, 75):.2f}, 90%分位={np.percentile(df, 90):.2f}"
                else:
                    fenbu_str = ""
                #反向求该组股票在前面下跌阶段的涨幅
                backward_str = ""
                if len(time_order[i]) > 4:
                    backward_ret = processor.get_stocks_during_delta(groups[group], time_order[i][3], time_order[i][4])
                    total_backward_profit = sum(backward_ret.values())
                    avg_backward_profit = total_backward_profit / len(backward_ret) if len(backward_ret.items()) > 0 else 0
                    backward_str = f"前期下跌阶段涨幅={avg_backward_profit:.2f}%"
                
                # 统计该组股票的一级行业分布
                industry_str = ""
                if a_stock_base:
                    industry_count = {}
                    for stock_code in groups[group]:
                        stock_code = str(stock_code).zfill(6)
                        if stock_code in a_stock_base and a_stock_base[stock_code].get('industry_level2'):
                            level2 = a_stock_base[stock_code]['industry_level2']
                            industry_count[level2] = industry_count.get(level2, 0) + 1
                    
                    sorted_industry = sorted(industry_count.items(), key=lambda x: x[1], reverse=True)[:5]
                    if sorted_industry:
                        industry_str = "行业分布: " + ", ".join([f"{name}({count}只)" for name, count in sorted_industry])
                
                print(f"{time_order[i][0]}~{time_order[i][1]}阶段，分组涨跌幅【{group_range_str}】的{count}只股票平均涨幅{avg_profit:.2f}%，胜率={win_rate:.2%}, 超过平均涨幅的股票占比={beyond_count_rate:.2%}, {fenbu_str}, {backward_str}, {industry_str}")
                print("==============================================")
            if time_order[i][3] if len(time_order[i])>3 else False:
                processor.backtrace_fantan(groups[-1], time_order[i][0], time_order[i][1])
        #保存outs.json
        with open(os.path.join(log_dir, f'outs{to}.json'), 'w', encoding='utf-8') as f:
            json.dump(outs, f, ensure_ascii=False, indent=4)
    return group_agg_result
#统计每个日期段的股票涨跌幅比例
def calculate_market_profit_by_day(start_date="2024-09-23", end_date=None):
    if not end_date:
        end_date = datetime.datetime.now().strftime("%Y-%m-%d")
    group_range = [-50, -40, -30, -20, 0, 20, 50, 100, 200, 500, 1000, 100000]
    
    output_dir = "stocks/agg"
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"{start_date}_agg.json")
    
    all_results = []
    last_date = None
    
    if os.path.exists(output_path):
        with open(output_path, 'r', encoding='utf-8') as f:
            all_results = json.load(f)
        if len(all_results) > 0:
            last_date = all_results[-1]['date']
            print(f"已加载 {len(all_results)} 条历史数据，最后日期: {last_date}")
    
    datas = history(symbol="SHSE.000300", frequency='1d', start_time=start_date, end_time=end_date, fields='symbol, eob', adjust=ADJUST_POST, df=False)
    trading_days = []
    for data in datas:
        trading_days.append(data['eob'].strftime('%Y-%m-%d'))
    
    trading_days.sort()
    
    start_idx = 0
    if last_date:
        for i, day in enumerate(trading_days):
            if day > last_date:
                start_idx = i
                break
        else:
            start_idx = len(trading_days)
    
    print(f"从索引 {start_idx} 开始获取新数据")
    
    new_count = 0
    
    for trade_day in trading_days[start_idx:]:
        time_orders = [
            [
                [start_date, trade_day, "统计时间段"],
            ],
        ]
        result = calculate_market_profit(time_orders, group_range=group_range, flag=1002025)
        
        if len(result) == 0:
            continue
        
        group_agg = result[0]['group_agg']
        total_stocks = sum(group_agg)
        
        if total_stocks == 0:
            continue
        
        negative_count = sum(group_agg[:5])
        negative_20_count = sum(group_agg[:4])
        
        negative_ratio = negative_count / total_stocks
        negative_20_ratio = negative_20_count / total_stocks
        
        result_item = {
            "st": start_date,
            "date": trade_day,
            "negative_ratio": negative_ratio,
            "negative_20_ratio": negative_20_ratio,
            "total_stocks": total_stocks,
            "negative_count": negative_count,
            "negative_20_count": negative_20_count,
            "group_agg": group_agg
        }
        all_results.append(result_item)
        new_count += 1
        
        if new_count % 30 == 0:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(all_results, f, ensure_ascii=False, indent=4)
            print(f"已保存 {new_count} 条新数据到 {output_path}")
    
    if new_count > 0:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(all_results, f, ensure_ascii=False, indent=4)
        print(f"数据已保存到 {output_path}，共新增 {new_count} 条")
    else:
        print(f"无需更新，数据已是最新")

#计算ETF在指定时间区间的平均涨幅
def calculate_etf_profit(time_orders):
    stock_list = ['159985','562700','159770','159870','560280','512690','159698','159928','159766','515210','512400','510880','516970','512880','159996','515220','512800','512200','159867','159326','159566','159625','512170','560080','512010','159859','159992','159611','516110','515790','159852','159869','512980','512660','512480','515050']
    stock_names = [' 豆粕 ',' 汽车零部件 ',' 机器人 ',' 化工 ',' 工程机械 ',' 酒 ',' 粮食 ',' 消费 ',' 旅游 ',' 钢铁 ',' 有色金属 ',' 红利 ',' 基建 ',' 证券 ',' 家电 ',' 煤炭 ',' 银行 ',' 房地产 ',' 畜牧 ',' 电网设备 ',' 储能电池 ',' 绿色电力 ',' 医疗 ',' 中药 ',' 医药 ',' 生物医药 ',' 创新药 ',' 电力 ',' 汽车 ',' 光伏 ',' 软件 ',' 游戏 ',' 传媒 ',' 军工 ',' 半导体 ',' 通信']
    
    stock_dict = dict(zip(stock_list, stock_names))

    processor = stock_price_processor.StockPirceProcessor()
    
    # 准备输出数据结构
    results = {}
    
    # 2. 对每个时间区间依次计算平均涨幅
    for idx, time_order in enumerate(time_orders):
        start_date = time_order[0]
        end_date = time_order[1]
        label = time_order[2] if len(time_order) > 2 else f"{start_date}~{end_date}"
        
        print(f"\n处理区间 {idx+1}/{len(time_orders)}: {label} ({start_date} 至 {end_date})")
        
        # 获取该区间内所有ETF的涨幅
        rets = processor.get_stocks_during_delta(stock_list, start_date, end_date)
        
        # 获取同期指数涨幅
        zhishu = {"SHSE.000905": "中证500", "SHSE.000852": "中证1000"}
        zhishu_rets = processor.get_stocks_during_delta(list(zhishu.keys()), start_date, end_date)
        
        if not rets:
            print(f"  警告: 区间 {label} 无数据返回")
            count = 0
            valid_etfs = {}
        else:
            count = len(rets)
            valid_etfs = rets
            
        # 打印每个证券的具体涨幅，按从大到小排序
        zhishu_str = "同期中证500涨幅{:.2f}%, 中证1000涨幅{:.2f}%".format(zhishu_rets["SHSE.000905"], zhishu_rets["SHSE.000852"])
        if valid_etfs:
            sorted_etfs = sorted(valid_etfs.items(), key=lambda x: x[1], reverse=True)
            print(f"  有效ETF数量: {count}, {zhishu_str}")
            for code, profit in sorted_etfs:
                name = stock_dict.get(code, "")
                print(f"    {code} {name}: {profit:.2f}%")
        else:
            print(f"  有效ETF数量: {count}, {zhishu_str}")
        
        results[label] = {
            "start_date": start_date,
            "end_date": end_date,
            "count": count,
            "zhishu_500": round(zhishu_rets["SHSE.000905"], 2),
            "zhishu_1000": round(zhishu_rets["SHSE.000852"], 2),
            "details": [f"{k} {stock_dict.get(k, '')}: {round(v, 2)}%" for k, v in sorted(valid_etfs.items(), key=lambda x: x[1], reverse=True)]
        }

    # 3. 把涨幅结果保存到out/etf/out.json
    output_dir = "out/etf"
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "out.json")
    
    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=4)
        print(f"\n结果已保存至: {output_path}")
    except Exception as e:
        print(f"保存结果时出错: {e}")

#绘制ETF累计涨幅折线图
def plot_etf_cumulative_profit(start_date, end_date):
    import matplotlib.pyplot as plt

    plt.rcParams['font.sans-serif'] = ['SimHei']
    plt.rcParams['axes.unicode_minus'] = False
    stock_list = ['159985','562700','159770','159870','560280','512690','159698','159928','159766','515210','512400','510880','516970','512880','159996','515220','512800','512200','159867','159326','159566','159625','512170','560080','512010','159859','159992','159611','516110','515790','159852','159869','512980','512660','512480','515050','SHSE.000905','SHSE.000852','511380','BK.007520']
    stock_names = [' 豆粕 ',' 汽车零部件 ',' 机器人 ',' 化工 ',' 工程机械 ',' 酒 ',' 粮食 ',' 消费 ',' 旅游 ',' 钢铁 ',' 有色金属 ',' 红利 ',' 基建 ',' 证券 ',' 家电 ',' 煤炭 ',' 银行 ',' 房地产 ',' 畜牧 ',' 电网设备 ',' 储能电池 ',' 绿色电力 ',' 医疗 ',' 中药 ',' 医药 ',' 生物医药 ',' 创新药 ',' 电力 ',' 汽车 ',' 光伏 ',' 软件 ',' 游戏 ',' 传媒 ',' 军工 ',' 半导体 ',' 通信','中证500','中证1000','可转债','微盘股']
    
    stock_dict = dict(zip(stock_list, stock_names))

    processor = stock_price_processor.StockPirceProcessor()
    
    # 获取每日涨幅数据
    daily_profits = processor.get_daily_profits(stock_list, start_date, end_date)
    
    if not daily_profits:
        print("无每日涨幅数据")
        return
    
    # 获取所有日期
    all_dates = set()
    for profits in daily_profits.values():
        all_dates.update(profits.keys())
    dates = sorted(all_dates)
    
    # 计算每个ETF的累计涨幅
    cumulative_profits = {}
    for code in stock_list:
        if code not in daily_profits:
            continue
        cumulative = [0.0]
        for date in dates:
            profit = daily_profits[code].get(date, 0.0)
            cumulative.append(cumulative[-1] + profit)
        cumulative_profits[code] = cumulative[1:]  # 去掉初始0
    
    # 按最后累计涨幅从大到小排序
    sorted_codes = sorted(
        cumulative_profits.keys(),
        key=lambda c: cumulative_profits[c][-1] if cumulative_profits[c] else float('-inf'),
        reverse=True
    )

    # 绘制折线图
    plt.figure(figsize=(14, 8))
    lines = []
    for code in sorted_codes:
        name = stock_dict.get(code, "")
        final_profit = cumulative_profits[code][-1]
        line, = plt.plot(
            dates,
            cumulative_profits[code],
            label=f"{code} {name} {final_profit:.2f}%"
        )
        line.set_picker(5)
        lines.append(line)
    
    # 启用 hover 提示
    try:
        cursor = mplcursors.cursor(lines, hover=True)
        @cursor.connect("add")
        def on_add(sel):
            label = sel.artist.get_label()
            date_label = ''
            if hasattr(sel, 'index') and sel.index is not None:
                try:
                    idx = int(sel.index)
                    date_label = dates[idx]
                    if isinstance(date_label, str) and len(date_label) >= 10:
                        date_label = date_label[5:]
                except Exception:
                    date_label = ''
            value = sel.target[1] if hasattr(sel, 'target') else None
            if value is not None:
                sel.annotation.set(text=f"{label}\n{date_label}: {value:.2f}%")
            else:
                sel.annotation.set(text=f"{label}\n{date_label}")
            sel.annotation.get_bbox_patch().set(alpha=0.8)
    except Exception as e:
        print(f"无法启用 hover 提示: {e}")

    plt.xlabel('日期')
    plt.ylabel('累计涨幅 (%)')
    plt.title(f'ETF累计涨幅折线图 ({start_date} 至 {end_date})')
    legend = plt.legend(bbox_to_anchor=(1.05, 1), loc='upper left')
    if legend is not None:
        legend_lines = legend.get_lines()
        legend_texts = legend.get_texts()
        lined = {}
        text_map = {}
        annotations = []
        for legline, origline in zip(legend_lines, lines):
            legline.set_picker(5)
            lined[legline] = origline
        for text, origline in zip(legend_texts, lines):
            text.set_picker(5)
            lined[text] = origline
            text_map[origline] = text
        def clear_annotations():
            nonlocal annotations
            for ann in annotations:
                ann.remove()
            annotations = []
        def highlight_line(picked_line):
            clear_annotations()
            xdata = picked_line.get_xdata()
            ydata = picked_line.get_ydata()
            for line in lines:
                if line is picked_line:
                    line.set_linewidth(3.5)
                    line.set_alpha(1.0)
                else:
                    line.set_linewidth(1.0)
                    line.set_alpha(0.15)
            for text in legend_texts:
                if text_map.get(picked_line) is text:
                    text.set_fontweight('bold')
                    text.set_color('red')
                else:
                    text.set_fontweight('normal')
                    text.set_color('black')
            for x, y in zip(xdata, ydata):
                x_label = x[5:] if isinstance(x, str) and len(x) >= 10 else x
                annotations.append(plt.text(x, y, f"{x_label}\n{y:.2f}%", fontsize=12, rotation=45, va='bottom', ha='left', color='black'))
        def on_pick(event):
            artist = event.artist
            if artist in lined:
                highlight_line(lined[artist])
            elif artist in lines:
                highlight_line(artist)
            else:
                return
            event.canvas.draw()
        plt.gcf().canvas.mpl_connect('pick_event', on_pick)

    plt.xticks(rotation=45)
    plt.tight_layout()
    plt.show()

#计算指定股票列表在某时间段的平均涨幅
def calculate_price_profit(start_date, end_date):
    stock_list = ['159985','562700','159770','159870','560280','512690','159698','159928','159766','515210','512400','510880','516970','512880','159996','515220','512800','512200','159867','159326','159566','159625','512170','560080','512010','159859','159992','159611','516110','515790','159852','159869','512980','512660','512480','515050']
    stock_names = [' 豆粕 ',' 汽车零部件 ',' 机器人 ',' 化工 ',' 工程机械 ',' 酒 ',' 粮食 ',' 消费 ',' 旅游 ',' 钢铁 ',' 有色金属 ',' 红利 ',' 基建 ',' 证券 ',' 家电 ',' 煤炭 ',' 银行 ',' 房地产 ',' 畜牧 ',' 电网设备 ',' 储能电池 ',' 绿色电力 ',' 医疗 ',' 中药 ',' 医药 ',' 生物医药 ',' 创新药 ',' 电力 ',' 汽车 ',' 光伏 ',' 软件 ',' 游戏 ',' 传媒 ',' 军工 ',' 半导体 ',' 通信']
    processor = stock_price_processor.StockPirceProcessor()
    start_date_list = {}
    end_date_list = {}
    for code in stock_list:
        start_date_list[code] = start_date
        end_date_list[code] = end_date
    avg_profit = processor.calculate_price_profit(stock_list, start_date_list, end_date_list, stock_names=stock_names)

#统计沪深300、中证500、中证1000每年节假日前后买入卖出的收益和胜率
def calculate_guoqing_profit(start_year, end_year):
    """
    统计沪深300、中证500、中证1000在每年5月1日(劳动节)、10月1日(国庆节)、春节(农历新年)前最后一个交易日收盘价买入，
    到节后第一个交易日开盘价、收盘价分别卖出的收益和胜率。
    start_year: int 开始年份
    end_year: int 结束年份
    """
    indices = {"SHSE.000300": "沪深300", "SHSE.000905": "中证500", "SHSE.000852": "中证1000"}
    holidays = [(5, 1, "5月1日"), (10, 1, "10月1日")]

    def print_summary(name, holiday_name, year_details, open_rets, close_rets):
        if not year_details:
            print(f"{name}: 无有效数据")
            return
        print(f"\n========== {name} ({start_year}~{end_year}) {holiday_name}前后买入卖出统计 ==========")
        for year, buy, sell, ret_open, ret_close in year_details:
            print(f"{year}年: 买入日{buy['eob'].strftime('%Y-%m-%d')}收盘价{buy['close']:.2f} -> 卖出日{sell['eob'].strftime('%Y-%m-%d')} "
                  f"开盘价{sell['open']:.2f}({ret_open:+.2f}%) 收盘价{sell['close']:.2f}({ret_close:+.2f}%)")
        win_open = sum(1 for r in open_rets if r > 0)
        win_close = sum(1 for r in close_rets if r > 0)
        avg_open = sum(open_rets) / len(open_rets)
        avg_close = sum(close_rets) / len(close_rets)
        print(f"开盘卖出: 平均收益{avg_open:+.2f}%, 胜率{win_open*100/len(open_rets):.1f}% ({win_open}/{len(open_rets)}年盈利)")
        print(f"收盘卖出: 平均收益{avg_close:+.2f}%, 胜率{win_close*100/len(close_rets):.1f}% ({win_close}/{len(close_rets)}年盈利)")

    #固定日期节假日
    def calc_holiday(month, day, holiday_name):
        for symbol, name in indices.items():
            year_details = []
            open_rets = []
            close_rets = []
            for year in range(start_year, end_year + 1):
                holiday = datetime.date(year, month, day)
                start_date = (holiday - datetime.timedelta(days=15)).strftime('%Y-%m-%d')
                end_date = (holiday + datetime.timedelta(days=15)).strftime('%Y-%m-%d')
                datas = history(symbol=symbol, frequency='1d', start_time=start_date, end_time=end_date,
                                fields='symbol, eob, open, close', adjust=ADJUST_POST, df=False)
                if not datas:
                    print(f"{name} {year}年{holiday_name}前/后15天内无数据")
                    continue
                datas = sorted(datas, key=lambda x: x['eob'])
                before = [d for d in datas if d['eob'].date() < holiday]
                after = [d for d in datas if d['eob'].date() >= holiday]
                if not before or not after:
                    print(f"{name} {year}年{holiday_name}前/后无交易日")
                    continue
                buy = before[-1]  #节前最后一个交易日
                sell = after[0]   #节后第一个交易日
                ret_open = (sell['open'] - buy['close']) / buy['close'] * 100
                ret_close = (sell['close'] - buy['close']) / buy['close'] * 100
                open_rets.append(ret_open)
                close_rets.append(ret_close)
                year_details.append((year, buy, sell, ret_open, ret_close))
            print_summary(name, holiday_name, year_details, open_rets, close_rets)

    #春节日期每年不同，通过1月15日~2月底窗口内最长停市间隔判断节前最后交易日和节后首个交易日
    def calc_chunjie():
        for symbol, name in indices.items():
            year_details = []
            open_rets = []
            close_rets = []
            for year in range(start_year, end_year + 1):
                start_date = f"{year}-01-15"
                end_date = f"{year}-02-28"
                datas = history(symbol=symbol, frequency='1d', start_time=start_date, end_time=end_date,
                                fields='symbol, eob, open, close', adjust=ADJUST_POST, df=False)
                if not datas:
                    print(f"{name} {year}年春节窗口内无数据")
                    continue
                datas = sorted(datas, key=lambda x: x['eob'])
                max_gap = 0
                best_i = -1
                for i in range(1, len(datas)):
                    gap = (datas[i]['eob'].date() - datas[i-1]['eob'].date()).days
                    if gap > max_gap:
                        max_gap = gap
                        best_i = i
                if best_i == -1 or max_gap < 5:
                    print(f"{name} {year}年春节窗口内未找到停市间隔")
                    continue
                buy = datas[best_i - 1]  #节前最后一个交易日
                sell = datas[best_i]     #节后第一个交易日
                ret_open = (sell['open'] - buy['close']) / buy['close'] * 100
                ret_close = (sell['close'] - buy['close']) / buy['close'] * 100
                open_rets.append(ret_open)
                close_rets.append(ret_close)
                year_details.append((year, buy, sell, ret_open, ret_close))
            print_summary(name, "春节", year_details, open_rets, close_rets)

    for month, day, holiday_name in holidays:
        calc_holiday(month, day, holiday_name)
    calc_chunjie()

def searchAnnounce(context):
    processor = stock_announce_processor.StockAnnounceProcessor(all_stocks_announce)
    processor.process()
    processor.print_intervals_over(700)
    processor.find_max_interval_and_print()

def searchChongZheng(context,start_date, end_date, need_daily=False):
    processor = context.stock_announce_processor
    processor.searchChongZheng(start_date, end_date)
    processor2 = stock_price_processor.StockPirceProcessor()
    end_dates = {}
    start_dates = {}
    print("chongzheng=", processor.chongzheng)
    next_year = str(int(end_date.split("-")[0]) + 1)
    for code in processor.chongzheng:
        end_dates[code] = end_date
        start_dates[code] = start_date.split("-")[0]+"-05-01"
    processor2.calculate_price_profit(set(processor.chongzheng), start_dates, end_dates, need_daily=need_daily)
def searcOther2Proxy(context, year):
    year2 =  year + 2
    year1 = year + 1
    year = str(year)
    year2 = str(year2)
    year1 = str(year1)
    searcOtherByTitle(context, year+"-01-01", year+"-12-31",
                    year+"-01-01", year1+"-12-31")
def searcCZProxy(context, year, need_daily=False):
    year = str(year)
    searchChongZheng(context, year+"-01-01", year+"-12-31", need_daily=need_daily)
def searcTuiShiProxy(context, year):
    year2 =  year + 2
    year3 = year + 1
    year = str(year)
    year2 = str(year2)
    year3 = str(year3)
    searchTuiShi(context, year+"-01-01", year+"-12-20",
                    year+"-12-31", year+"-11-19")
def searchTuiShi(context, start, end,  price_end, price_start=None):
    processor = context.stock_announce_processor
    processor2 = stock_price_processor.StockPirceProcessor()
    processor.searchTuiShi(start, end)
    s1 = set(processor.tuishi)
    processor2.calculate_stock_mv2(s1, price_end)
    end_date = {}
    for code in s1:
        end_date[code] = price_end
        if price_start:
            processor.tuishi_date[code] = price_start
    
    processor2.calculate_price_profit(s1, processor.tuishi_date, end_date)

def searchHaveTuiShi(context):
    processor = context.stock_announce_processor
    processor.searchHaveTuiShi()
def searchHaveChangeMainFolder(context):
    processor = context.stock_announce_processor
    processor.searchHaveChangeMainFolder()

def searcReallyTuiShiProxy(context, year, need_cz=False, need_daily=False,
                           need_tuishi=False, price_end=None, 
                            price_start=None, ):
    year2 =  year + 2
    year3 = year + 1
    year = str(year)
    year2 = str(year2)
    searcReallyTuiShi(context, year+"-01-01", year+"-12-20",
                    year+"-01-01", year2+"-01-01",
                    price_end, need_cz=need_cz, 
                    price_start=price_start, need_daily=need_daily,
                    need_tuishi=need_tuishi)

def searcReallyTuiShi(context, start, end, start_have, end_have, price_end, 
                      price_start=None, need_cz=False, need_daily=False,
                      need_tuishi=False):
    processor2 = stock_price_processor.StockPirceProcessor()
    processor = context.stock_announce_processor
    if not need_tuishi:
        processor.searchHaveTuiShi(start_have, end_have)
    processor.searchTuiShi(start, end)
    if not need_cz:
        processor.searchPreChongZheng(start, end)
    s1 = set(processor.tuishi)
    s2 = set(processor.have_tuishi)
    spre = set(processor.pre_chongzheng)
    s5 = s1-s2
    s5 = s5 - spre
    print("有风险警示但没有退市的股票=", len(s5), s5)
    s4 = s2-s1
    print("实际退市但没有风险警示的股票列表=",len(s4), s4)
    s3 = s1.intersection(s2)
    print("可能退市的股票数=", len(s1),"真的退市股票数=", len(s3), s3)
    processor2.calculate_stock_mv2(s5, price_end)
    end_date = {}
    for code in s5:
        end_date[code] = price_end
        if price_start:
            processor.tuishi_date[code] = price_start
    
    processor2.calculate_price_profit(s5, processor.tuishi_date, end_date, need_daily=need_daily)
    

def searcOther(context, start, end, start_have, end_have, price_end):
    processor = context.stock_announce_processor
    processor.searchHaveTuiShi(start_have, end_have)
    processor.searchOther(start, end)
    s1 = set(processor.other)
    s2 = set(processor.have_tuishi)
    s5 = s1-s2
    print("有风险警示但没有退市的股票=", len(s5), s5)
    end_date = {}
    for code in s5:
        end_date[code] = price_end
    processor2 = stock_price_processor.StockPirceProcessor()
    processor2.calculate_price_profit(s5, processor.other_date, end_date)
def searcOtherByTitle(context, start, end, start_have, end_have):
    processor = context.stock_announce_processor
    processor.searchHaveTuiShi(start_have, end_have)
    processor.searchOtherByTitle(start, end)
    s1 = set(processor.other2)
    s2 = set(processor.have_tuishi)
    s5 = s1-s2
    print("有风险警示但没有退市的股票=", len(s5), s5)
    processor2 = stock_price_processor.StockPirceProcessor()
    processor2.calculate_price_profit(s5, processor.other2_start_date, processor.other2_end_date)
# 从本地文件加载所有A股代码
def loadAllA():
    f = root_dir + all_a_file
    with open(f, 'r', encoding='utf-8') as file:
        datas = json.load(file)
        stock_num = len(datas)
        for i in range(stock_num):
            all_a_stocks.append(datas[i])
        print("local_a_stock_num=", stock_num)

def load_stock_A_base():
    with open('stocks/all_base.json', 'r', encoding='utf-8') as file:
            base = json.load(file)
    a_stock_base = {}
    for item in base:
        a_stock_base[item['stock_code']] = item
    return a_stock_base

def download_all_a_stock_kline(stock_list=all_a_stocks):
    processor = stock_price_processor.StockPirceProcessor()
    processor.download_stock_kline_data(stock_list, start_date="2014-01-02")    
    processor.download_st_history(stock_list)

def download_all_a_stock_valuation(stock_list=all_a_stocks):
    """下载全部A股的估值指标全字段数据（首次全量、之后每日增量）"""
    processor = stock_price_processor.StockPirceProcessor()
    processor.download_valuation_history(stock_list)

def download_all_stock_finance_tables(stock_list=all_a_stocks, stall_exit=False):
    """下载全部A股的利润表/现金流量表/财务主要指标/财务衍生指标（首次全量、之后每日增量）"""
    processor = stock_price_processor.StockPirceProcessor()
    processor.download_finance_tables(stock_list, stall_exit=stall_exit)

def run_finance_tables_subprocess(timeout=7200):
    """以子进程方式执行财务报表下载，避免掘金接口挂起阻塞定时任务线程"""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'domain.py')
    proc = None
    try:
        proc = subprocess.Popen([sys.executable, script, '10002'], cwd=os.path.dirname(script))
        proc.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        if proc:
            proc.kill()
        print("财务报表下载子进程超时，已强制结束")
        return False
    except Exception as e:
        print(f"财务报表下载子进程异常: {e}")
        return False
    


# 资产负债表字段(46个,去重后),按20个/次上限拆块调用
balance_fields = [
    "mny_cptl", "trd_fin_ast", "note_acct_rcv", "acct_rcv_fin", "oth_rcv",
    "ttl_oth_rcv", "invt", "contr_ast", "ncur_ast_one_y", "oth_cur_ast",
    "ttl_cur_ast", "lt_rcv", "lt_eqy_inv", "oth_eqy_inv", "fix_ast",
    "const_prog", "cptl_bio_ast", "rig_ast", "intg_ast", "gw",
    "lt_ppay_exp", "dfr_tax_ast", "oth_ncur_ast", "ttl_ncur_ast", "oth_ast",
    "ttl_ast", "sht_ln", "adv_acct", "contr_liab", "note_acct_pay",
    "emp_comp_pay", "tax_pay", "ttl_oth_pay", "ncur_liab_one_y", "oth_cur_liab",
    "ttl_cur_liab", "lt_ln", "lt_pay", "leas_liab", "dfr_tax_liab",
    "bnd_pay", "ttl_ncur_liab", "ttl_liab", "ret_prof", "ttl_eqy_pcom",
    "min_sheqy",
]

def download_all_stock_balance(start_date=None, end_date=None, rpt_type=None,
                               stock_list=all_a_stocks):
    """从掘金接口下载所有A股资产负债表,增量更新到 stocks/finance/zzfzb/{code[:2]}/{code}.json
    start_date/end_date: 报告日期范围,None表示全部
    rpt_type: 报表类型,None表示不限(1-一季报 6-中报 9-三季报 12-年报)
    增量标准: 每只股票从本地已有最新报告期的次日开始下载(不限报表类型),
              本地已存在某(rpt_date, rpt_type)则不再更新
    """
    finance_dir = root_dir + "finance/zzfzb/"
    processor = stock_price_processor.StockPirceProcessor()
    total = len(stock_list)
    for idx, code in enumerate(stock_list):
        # 每50个股票间隔200-300ms,避免触发流控
        if idx > 0 and idx % 50 == 0:
            time.sleep(random.uniform(0.2, 0.3))
        code = str(code).zfill(6)
        symbol = processor.get_stock_symbol(code)
        f = os.path.join(finance_dir, code[:2], code + ".json")
        # 读取本地已有记录,得到已存在的(rpt_date, rpt_type)集合
        local_records = []
        if os.path.exists(f):
            with open(f, "r", encoding="utf-8") as file:
                local_records = json.load(file)
        existing_keys = set()
        for rec in local_records:
            existing_keys.add((rec["rpt_date"], rec["rpt_type"]))
        # 增量起点: 本地最新报告期的次一日;本地无数据时用传入的start_date
        local_latest = max((rec["rpt_date"] for rec in local_records), default=None)
        if local_latest:
            latest_dt = datetime.datetime.strptime(local_latest, "%Y-%m-%d").date()
            # 下一报告期截止日: Q1=0331, Q2=0630, Q3=0930, Q4=1231
            quarter_ends = [datetime.date(latest_dt.year, 3, 31), datetime.date(latest_dt.year, 6, 30),
                            datetime.date(latest_dt.year, 9, 30), datetime.date(latest_dt.year, 12, 31)]
            next_end = next((q for q in quarter_ends if q > latest_dt), None)
            if next_end is None:
                next_end = datetime.date(latest_dt.year + 1, 3, 31)
            # 尚未到下一报告期截止日,不会产生新报告期,跳过
            if datetime.date.today() < next_end:
                continue
            stock_start = (latest_dt + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
        else:
            stock_start = start_date
        # 字段按20个/次上限分块,逐块调用时序接口,按(rpt_date, rpt_type)这是API接口限制死的，一次只能20个
        field_chunks = [balance_fields[i:i + 20] for i in range(0, len(balance_fields), 20)]
        merged = {}
        ok = True
        for chunk in field_chunks:
            try:
                ret = stk_get_fundamentals_balance(
                    symbol, ",".join(chunk), rpt_type=rpt_type, data_type=202,
                    start_date=stock_start, end_date=end_date, df=False)
            except Exception as e:
                ok = False
                print("下载失败:", code, e)
                break
            if ret:
                for rec in ret:
                    rpt_date = str(rec["rpt_date"])
                    rpt_type_v = int(rec["rpt_type"])
                    key = (rpt_date, rpt_type_v)
                    item = merged.get(key)
                    if item is None:
                        item = {
                            "rpt_date": rpt_date,
                            "rpt_type": rpt_type_v,
                            "data_type": int(rec.get("data_type", 202)),
                            "pub_date": str(rec.get("pub_date") or ""),
                        }
                        merged[key] = item
                    for field_name in chunk:
                        val = rec.get(field_name)
                        if val is None or (isinstance(val, float) and np.isnan(val)):
                            item[field_name] = None
                        else:
                            item[field_name] = float(val)
        if not ok:
            continue
        # 只追加本地不存在的记录
        new_records = [merged[k] for k in merged if k not in existing_keys]
        if not new_records:
            if (idx + 1) % 100 == 0:
              print("已处理:", idx + 1, "/", total, "新增:", len(new_records))
            continue
        local_records.extend(new_records)
        os.makedirs(os.path.join(finance_dir, code[:2]), exist_ok=True)
        with open(f, "w", encoding="utf-8") as file:
            json.dump(local_records, file, ensure_ascii=False, indent=2)
        if (idx + 1) % 100 == 0:
            print("已处理:", idx + 1, "/", total, "新增:", len(new_records))
    print("资产负债表下载完成")

def load_local_all():
    f = root_dir + all_file
    with open(f, 'r', encoding='utf-8') as file:
        datas = json.load(file)
        stock_num = len(datas)
        for i in range(stock_num):
            all_stocks[datas[i]] = 1
        print("local_stock_num=", stock_num)
    
def load_remote_all():
    page_size = "200"
    page_num = 1
    url2 = all_stocks_url.replace("$PAGE_SIZE$", page_size)
    need_update = False
    while True:
        url3 = url2.replace("$PAGE_NUM$", str(page_num))
        print(url3)
        ret = get_message(page_num, url3)
        #print(ret)
        ret = json.loads(ret)
        if ret["data"] != None and ret["rc"] == 0:
            diff = ret["data"]["diff"]
            diff_len = len(diff)
            for i in range(diff_len):
                detail = diff[i]
                code = detail["f12"]
                if code in all_stocks:
                    pass
                else:
                    all_stocks[code] = 1
                    need_update = True
        else:
            break
        page_num = page_num + 1
        
        #print(ret)
        pass
    return need_update

def UpdateBaseInfo():
    base_file = root_dir+base_dir
    for key in all_stocks:
        f = base_file + key + ".json"
        if os.path.exists(f):
            pass
        else:
            getStockInfo(key)
        
def getStockFinance(code):
 
 pass

def getStockInfo(code):
    url2 = stock_info_url.replace("$CODE$", code)
    ret = get_message(code, url2)
    base_info = stock_base_info.StocKBaseInfo()
    soup = BeautifulSoup(ret, 'html.parser')
    security_info = soup.find(id="security_info")
    for elem in security_info.find_all("li"):
        span = elem.find_all("span")
        if len(span) == 2:
            key = span[0].get_text().strip()
            value = span[1].get_text().strip()
            if key == "市场分层":
                base_info.level = value
            elif key == "挂牌日期":
                base_info.birth_date = value
            elif key == "持续督导券商":
                base_info.quanshang = value
            elif key == "证券简称":
                base_info.stock_name = value
            elif key == "证券代码":
                base_info.stock_code = value
    if base_info.stock_code == "-":
        return
    company_info = soup.find(id="company_info")
    for elem in company_info.find_all("li"):
        span = elem.find_all("span")
        if len(span) == 2:
            key = span[0].get_text().strip()
            value = span[1].get_text().strip()
            if key == "公司全称":
                base_info.long_name = value
            elif key == "实际控制人":
                base_info.boss_name = value
            elif key == "主营业务":
                base_info.main_business = value
            elif key == "公司简介":
                base_info.introduce = value 
    f = root_dir + base_dir + code + ".json"
    with open(f, 'w', encoding='utf-8') as file:
        json.dump(base_info.__dict__, file, indent=4, ensure_ascii=False)
    


def updateAll():
    js = []
    for key in all_stocks:
        js.append(key)
    f = root_dir + all_file
    with open(f, 'w', encoding='utf-8') as file:
        json.dump(js, file, indent=4, ensure_ascii=False)

def get_message(code, webhook_url, headers=None):
    
    
    response = requests.get(webhook_url, headers=headers)
    if response.status_code == 200:
        return response.text
    else:
        print("消息发送失败", code)
        return ""
def get_all_a(context):
    all = []
    old_all_stocks = []
    f = "stocks/all_a.json"
    with open(f, 'r', encoding='utf-8') as file:
        datas = json.load(file)
        stock_num = len(datas)
        for i in range(stock_num):
            old_all_stocks.append(datas[i])
    today = datetime.date.today().strftime("%Y-%m-%d")
    
    processor = FetchAllAStocks()
    all_codes = processor.fetch_all()

    s1 = set(old_all_stocks)
    s2 = set(all_codes)
    s3 = s1 | s2
    all_new = list(s3)
    print("all_new", len(all_new))
    
    with open(f, 'w', encoding='utf-8') as file:
        json.dump(all_new, file, indent=4, ensure_ascii=False)

def find(idx, all, date):
    ret = stk_get_index_constituents(index=idx, trade_date=date)
    ret = ret["symbol"].tolist()
    l = len(ret)
    for i in range(l):
        all.append(ret[i].split('.')[1])    

class _AttrDict(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as e:
            raise AttributeError(key) from e
    def __setattr__(self, key, value):
        self[key] = value

if __name__ == '__main__':
    set_token("09aef9a2c661a1d621024f2c95eaa76d27fdb3ea")
    context = _AttrDict()
    context.flag = 0 if arg_flag == -1 else arg_flag
    doinit(context)
