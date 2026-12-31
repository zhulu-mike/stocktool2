# coding=utf-8
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from gm.api import *
import glob
import json
import os
import threading
import time
import pandas as pd

from file_utils import KZZ_PATH, save_json_atomic

ST_BACKFILL_START = '2015-01-01'  # ST 历史补齐起点
ST_BACKFILL_WORKERS = 16          # 补齐历史时并发拉取的线程数

# 掘金 stk_get_daily_valuation 支持的全部估值指标字段（35 个）
VALUATION_FIELDS = [
    'pe_ttm', 'pe_lyr', 'pe_mrq', 'pe_1q', 'pe_2q', 'pe_3q',
    'pe_ttm_cut', 'pe_lyr_cut', 'pe_mrq_cut', 'pe_1q_cut', 'pe_2q_cut', 'pe_3q_cut',
    'pb_lyr', 'pb_mrq', 'pb_lyr_1', 'pb_mrq_1',
    'pcf_ttm_oper', 'pcf_ttm_ncf', 'pcf_lyr_oper', 'pcf_lyr_ncf',
    'ps_ttm', 'ps_lyr', 'ps_mrq', 'ps_1q', 'ps_2q', 'ps_3q',
    'peg_lyr', 'peg_mrq', 'peg_1q', 'peg_2q', 'peg_3q',
    'peg_np_cgr', 'peg_npp_cgr', 'dy_ttm', 'dy_lfy',
]
VALUATION_FIELD_BATCH = 20                # 接口单次最多 20 个字段
VALUATION_BACKFILL_START = '2015-01-01'   # 首次全量下载起点
VALUATION_WORKERS = 8                     # 全量下载并发线程数
VALUATION_FAST_TAIL_DAYS = 60             # 本地最新日期在此天数内走截面接口批量补，否则逐只回补
KLINE_FAST_TAIL_DAYS = 60                 # K线本地最新日期在此天数内走批量接口，否则逐只回补

# 财务报表（利润表/现金流量表/财务主要指标/财务衍生指标）字段，按掘金文档全量字段
INCOME_FIELDS = [
    'ttl_inc_oper', 'inc_oper', 'net_inc_int', 'exp_int', 'net_inc_fee_comm', 'inc_rin_prem',
    'net_inc_secu_agy', 'inc_fee_comm', 'in_prem_earn', 'inc_in_biz', 'rin_prem_cede',
    'unear_prem_rsv', 'net_inc_uw', 'net_inc_cust_ast_mgmt', 'inc_fx', 'inc_other_oper',
    'inc_oper_balance', 'ttl_inc_oper_other', 'ttl_cost_oper', 'cost_oper', 'exp_oper',
    'biz_tax_sur', 'exp_sell', 'exp_adm', 'exp_rd', 'exp_fin', 'int_fee', 'inc_int',
    'exp_oper_adm', 'exp_rin', 'rfd_prem', 'comp_pay', 'rin_clm_pay', 'draw_insur_liab',
    'amor_insur_liab', 'exp_ph_dvd', 'exp_fee_comm', 'other_oper_cost', 'oper_exp_balance',
    'exp_oper_other', 'ttl_cost_oper_other', 'inc_inv', 'inv_inv_jv_p', 'inc_ast_dspl',
    'ast_impr_loss', 'cred_impr_loss', 'inc_fv_chg', 'inc_other', 'oper_prof_balance',
    'oper_prof', 'inc_noper', 'exp_noper', 'ttl_prof_balance', 'oper_prof_other', 'ttl_prof',
    'inc_tax', 'net_prof', 'oper_net_prof', 'net_prof_pcom', 'min_int_inc', 'end_net_prof',
    'net_prof_other', 'eps_base', 'eps_dil', 'other_comp_inc', 'other_comp_inc_pcom',
    'other_comp_inc_min', 'ttl_comp_inc', 'ttl_comp_inc_pcom', 'ttl_comp_inc_min',
    'prof_pre_merge', 'net_rsv_in_contr', 'net_pay_comp', 'net_loss_ncur_ast',
    'amod_fin_asst_end', 'cash_flow_hedging_pl', 'cur_trans_diff', 'gain_ncur_ast',
    'afs_fv_chg_pl', 'oth_eqy_inv_fv_chg', 'oth_debt_inv_fv_chg', 'oth_debt_inv_cred_impr',
]
CASHFLOW_FIELDS = [
    'cash_rcv_sale', 'net_incr_cust_dpst_ob', 'net_incr_cust_dpst', 'net_incr_dpst_ob',
    'net_incr_brw_cb', 'net_incr_ln_fm_oth', 'cash_rcv_orig_in', 'net_cash_rcv_rin_biz',
    'net_incr_ph_dpst_inv', 'net_decrdpst_cb_ob', 'net_decr_cb', 'net_decr_ob_fin_inst',
    'net_cert_dpst', 'net_decr_trd_fin', 'net_incr_trd_liab', 'cash_rcv_int_fee',
    'cash_rcv_int', 'cash_rcv_fee', 'net_incr_lnfm_sell_repo', 'net_incr_ln_fm',
    'net_incr_sell_repo', 'net_decr_lnto_pur_resell', 'net_decr_ln_cptl', 'net_dect_pur_resell',
    'net_incr_repo', 'net_decr_repo', 'tax_rbt_rcv', 'net_cash_rcv_trd', 'cash_rcv_oth_oper',
    'net_cash_agy_secu_trd', 'cash_rcv_pur_resell', 'net_cash_agy_secu_uw', 'cash_rcv_dspl_debt',
    'canc_loan_rcv', 'cf_in_oper', 'cash_pur_gds_svc', 'net_incr_ln_adv_cust',
    'net_decr_brw_cb', 'net_incr_dpst_cb_ob', 'net_incr_cb', 'net_incr_ob_fin_inst',
    'net_decr_dpst_ob', 'net_decr_issu_cert_dpst', 'net_incr_lnto_pur_resell', 'net_incr_ln_to',
    'net_incr_pur_resell', 'net_decr_lnfm_sell_repo', 'net_decr_ln_fm', 'net_decr_sell_repo',
    'net_incr_trd_fin', 'net_decr_trd_liab', 'cash_pay_indem_orig', 'net_cash_pay_rin_biz',
    'cash_pay_int_fee', 'cash_pay_int', 'cash_pay_fee', 'ph_dvd_pay', 'net_decr_ph_dpst_inv',
    'cash_pay_emp', 'cash_pay_tax', 'net_cash_pay_trd', 'cash_pay_oth_oper',
    'net_incr_dspl_trd_fin', 'cash_pay_fin_leas', 'net_decr_agy_secu_pay', 'net_decr_dspl_trd_fin',
    'cf_out_oper', 'net_cf_oper', 'cash_rcv_sale_inv', 'inv_inc_rcv', 'cash_rcv_dvd_prof',
    'cash_rcv_dspl_ast', 'cash_rcv_dspl_sub_oth', 'cash_rcv_oth_inv', 'cf_in_inv',
    'pur_fix_intg_ast', 'cash_out_dspl_sub_oth', 'cash_pay_inv', 'net_incr_ph_plge_ln',
    'add_cash_pled_dpst', 'net_incr_plge_ln', 'net_cash_get_sub', 'net_pay_pur_resell',
    'cash_pay_oth_inv', 'cf_out_inv', 'net_cf_inv', 'cash_rcv_cptl', 'sub_rcv_ms_inv',
    'brw_rcv', 'cash_rcv_bnd_iss', 'net_cash_rcv_sell_repo', 'cash_rcv_oth_fin',
    'issu_cert_dpst', 'cf_in_fin_oth', 'cf_in_fin', 'cash_rpay_brw', 'cash_pay_bnd_int',
    'cash_pay_dvd_int', 'sub_pay_dvd_prof', 'cash_pay_oth_fin', 'net_cash_pay_sell_repo',
    'cf_out_fin', 'net_cf_fin', 'efct_er_chg_cash', 'net_incr_cash_eq', 'cash_cash_eq_bgn',
    'cash_cash_eq_end', 'net_prof', 'ast_impr', 'accr_prvs_ln_impa', 'accr_prvs_oth_impa',
    'accr_prem_rsv', 'accr_unearn_prem_rsv', 'defr_fix_prop', 'depr_oga_cba',
    'amor_intg_ast_lt_exp', 'amort_intg_ast', 'amort_lt_exp_ppay', 'dspl_ast_loss',
    'fair_val_chg_loss', 'fv_chg_loss', 'dfa', 'fin_exp', 'inv_loss', 'exchg_loss',
    'dest_incr', 'loan_decr', 'cash_pay_bnd_int_iss', 'dfr_tax', 'dfr_tax_ast_decr',
    'dfr_tax_liab_incr', 'invt_decr', 'decr_rcv_oper', 'incr_pay_oper', 'oth', 'cash_end',
    'cash_bgn', 'cash_eq_end', 'cash_eq_bgn', 'cred_impr_loss', 'est_liab_add', 'dr_cnv_cptl',
    'cptl_bnd_expr_one_y', 'fin_ls_fix_ast', 'amort_dfr_inc', 'depr_inv_prop', 'trd_fin_decr',
    'im_net_cf_oper', 'im_net_incr_cash_eq',
]
FINANCE_PRIME_FIELDS = [
    'eps_basic', 'eps_dil', 'eps_basic_cut', 'eps_dil_cut', 'net_cf_oper_ps', 'bps_pcom_ps',
    'ttl_ast', 'ttl_liab', 'share_cptl', 'ttl_inc_oper', 'inc_oper', 'oper_prof', 'ttl_prof',
    'ttl_eqy_pcom', 'net_prof_pcom', 'net_prof_pcom_cut', 'roe', 'roe_weight_avg', 'roe_cut',
    'roe_weight_avg_cut', 'net_cf_oper', 'eps_yoy', 'inc_oper_yoy', 'ttl_inc_oper_yoy',
    'net_prof_pcom_yoy', 'bps_sh', 'net_asset', 'net_prof', 'net_prof_cut',
]
FINANCE_DERIV_FIELDS = [
    'eps_basic', 'eps_dil2', 'eps_dil', 'eps_basic_cut', 'eps_dil2_cut', 'eps_dil_cut', 'bps',
    'net_cf_oper_ps', 'ttl_inc_oper_ps', 'inc_oper_ps', 'ebit_ps', 'cptl_rsv_ps', 'sur_rsv_ps',
    'retain_prof_ps', 'retain_inc_ps', 'net_cf_ps', 'fcff_ps', 'fcfe_ps', 'ebitda_ps', 'roe',
    'roe_weight', 'roe_avg', 'roe_cut', 'roe_weight_cut', 'ocf_toi', 'eps_dil_yoy',
    'net_cf_oper_ps_yoy', 'ttl_inc_oper_yoy', 'inc_oper_yoy', 'oper_prof_yoy', 'ttl_prof_yoy',
    'net_prof_pcom_yoy', 'net_prof_pcom_cut_yoy', 'net_cf_oper_yoy', 'roe_yoy', 'net_asset_yoy',
    'ttl_liab_yoy', 'ttl_asset_yoy', 'net_cash_flow_yoy', 'bps_gr_begin_year',
    'ttl_asset_gr_begin_year', 'ttl_eqy_pcom_gr_begin_year', 'net_debt_eqy_ev',
    'int_debt_eqy_ev', 'eps_bas_yoy', 'ebit', 'ebitda', 'ebit_inverse', 'ebitda_inverse',
    'nr_prof_loss', 'net_prof_cut', 'gross_prof', 'oper_net_inc', 'val_chg_net_inc', 'exp_rd',
    'ttl_inv_cptl', 'work_cptl', 'net_work_cptl', 'tg_asset', 'retain_inc', 'int_debt',
    'net_debt', 'curr_liab_non_int', 'ncur_liab_non_int', 'fcff', 'fcfe', 'cur_depr_amort',
    'eqy_mult_dupont', 'net_prof_pcom_np', 'net_prof_tp', 'ttl_prof_ebit', 'roe_cut_avg',
    'roe_add', 'roe_ann', 'roa', 'roa_ann', 'jroa', 'jroa_ann', 'roic', 'sale_npm', 'sale_gpm',
    'sale_cost_rate', 'sale_exp_rate', 'net_prof_toi', 'oper_prof_toi', 'ebit_toi',
    'ttl_cost_oper_toi', 'exp_oper_toi', 'exp_admin_toi', 'exp_fin_toi', 'ast_impr_loss_toi',
    'ebitda_toi', 'oper_net_inc_tp', 'val_chg_net_inc_tp', 'net_exp_noper_tp', 'inc_tax_tp',
    'net_prof_cut_np', 'eqy_mult', 'curr_ast_ta', 'ncurr_ast_ta', 'tg_ast_ta',
    'ttl_eqy_pcom_tic', 'int_debt_tic', 'curr_liab_tl', 'ncurr_liab_tl', 'ast_liab_rate',
    'quick_rate', 'curr_rate', 'cons_quick_rate', 'liab_eqy_rate', 'ttl_eqy_pcom_tl',
    'ttl_eqy_pcom_debt', 'tg_ast_tl', 'tg_ast_int_debt', 'tg_ast_net_debt', 'ebitda_tl',
    'net_cf_oper_tl', 'net_cf_oper_int_debt', 'net_cf_oper_curr_liab', 'net_cf_oper_net_liab',
    'ebit_int_cover', 'long_liab_work_cptl', 'ebitda_int_debt', 'oper_cycle',
    'inv_turnover_days', 'acct_rcv_turnover_days', 'inv_turnover_rate',
    'acct_rcv_turnover_rate', 'curr_ast_turnover_rate', 'fix_ast_turnover_rate',
    'ttl_ast_turnover_rate', 'cash_rcv_sale_oi', 'net_cf_oper_oi', 'net_cf_oper_oni',
    'cptl_exp_da', 'cash_rate', 'acct_pay_turnover_days', 'acct_pay_turnover_rate',
    'net_oper_cycle', 'ttl_cost_oper_yoy', 'net_prof_yoy', 'net_cf_oper_np',
]
FINANCE_FIELD_BATCH = 20          # 接口单次最多 20 个字段
FINANCE_BACKFILL_START = '2015-01-01'
FINANCE_DATA_TYPE = None           # 合并口径：有调整用 102，否则退 101/100（接口默认行为）
FINANCE_WORKERS = 8
FINANCE_STALL_TIMEOUT = 240        # 连续无任务完成超过该秒数则判定卡死并退出，便于外层自动重启

# 四张财务报表：名称、本地目录、接口函数、字段
FINANCE_TABLES = [
    {'name': '利润表', 'dir': 'lrb', 'func': stk_get_fundamentals_income, 'fields': INCOME_FIELDS},
    {'name': '现金流量表', 'dir': 'xjllb', 'func': stk_get_fundamentals_cashflow, 'fields': CASHFLOW_FIELDS},
    {'name': '财务主要指标', 'dir': 'zyzb', 'func': stk_get_finance_prime, 'fields': FINANCE_PRIME_FIELDS},
    {'name': '财务衍生指标', 'dir': 'yszb', 'func': stk_get_finance_deriv, 'fields': FINANCE_DERIV_FIELDS},
]

class StockPirceProcessor:
   
    def __init__(self):
        pass
    def get_stock_symbol(self, stock):
        if isinstance(stock, str):
            if stock.startswith("SHSE.") or stock.startswith("SZSE.") or stock.startswith("BK.")or stock.startswith("BJSE."):
                return stock
        
        if isinstance(stock, str):
            stock = int(stock)
        stock = f'{stock:06d}'
        if stock.startswith("920"):
            ssymbol = f'BJSE.{stock}'
        elif stock.startswith("6"):
            ssymbol = f'SHSE.{stock}'
        elif stock.startswith("9"):
            ssymbol = f'SHSE.{stock}'
        elif stock.startswith("12"):
            ssymbol = f'SZSE.{stock}'
        elif stock.startswith("11"):
            ssymbol = f'SHSE.{stock}'
        elif stock.startswith("15"):
            ssymbol = f'SZSE.{stock}'
        elif stock.startswith("5"):
            ssymbol = f'SHSE.{stock}'
        elif stock.startswith("2"):
            ssymbol = f'SZSE.{stock}'
        else:
            ssymbol = f'SZSE.{stock}'
        return ssymbol
    
    def get_stocks_by_listed_year(self, stock_list):
        """
        获取给定股票列表的上市日期，按年份分组统计。
        stock_list: list of stock codes
        返回一个字典，键为上市年份，值为该年份上市的股票数量。
        """
        symbols = []
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            symbols.append(symbol)
        
        # 获取股票基本信息（包括上市日期）
        stock_info = get_symbol_infos(sec_type1=1010, sec_type2=101001, symbols=symbols, df=False)
        
        # 按年份分组统计
        year_count = {}
        for info in stock_info:
            listed_date = info.get('listed_date')
            if listed_date:
                # listed_date 可能是 datetime 对象或字符串
                if hasattr(listed_date, 'strftime'):
                    year = listed_date.strftime('%Y')
                else:
                    year = str(listed_date)[:4]
                if year not in year_count:
                    year_count[year] = 0
                year_count[year] += 1
        
        # 按年份排序输出
        sorted_years = sorted(year_count.items(), key=lambda x: x[0])
        print(f"总数={len(stock_list)}只股票，各年份上市股票数量：")
        for year, count in sorted_years:
            print(f"  {year}年: {count}只")
        
        return year_count
    #取莫一日涨幅最好的一批股票，回测它后面一段时间的表现
    def backtrace_fantan(self, stock_list, start_date, end_date):
        """
        获取指定股票列表在某一时间段内的涨跌幅。
        stock_list: list of stock codes
        start_date: str, "YYYY-MM-DD"，第一天应该是调整的最后一天，如果后面价格低于这个价格就卖掉
        end_date: str, "YYYY-MM-DD"
        返回一个字典，键为股票代码，值为涨跌幅百分比。
        """
        result = {}
        symbols = []
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            symbols.append(symbol)
        datas = history(symbol=symbols, frequency='1d', start_time=start_date,  end_time=end_date, fields='symbol,low ,close', adjust=ADJUST_POST, df= False)
        stock_datas = {}
        first_day_price = {}
        stock_profit = {}
        #先按每个股票归类
        for data in datas:
            if data['symbol'] not in stock_datas:
                first_day_price[data['symbol']] = [data['low'], data['close']]
                stock_datas[data['symbol']] = []
            else:
                stock_datas[data['symbol']].append(data)
            if len(stock_datas[data['symbol']]) == 1:
                #以第二天的收盘价当买入价
                first_day_price[data['symbol']][1] = data['close']
    
        for symbol, stock_data in stock_datas.items():
            min_price = first_day_price[symbol][0]
            for ii in range(1, len(stock_data)):
                if stock_data[ii]['low'] < min_price:
                    stock_profit[symbol] = (min_price - first_day_price[symbol][1]) / first_day_price[symbol][1] * 100
                    #print(f"股票代码: {symbol}, 买入价格: {first_day_price[symbol][1]}, 止损最低价格: {min_price}, 涨跌幅: {stock_profit[symbol]:.2f}%")
                    break
            #如果没有跌破止损价，最后以最后一天的收盘价卖出
            if symbol not in stock_profit and len(stock_data)>0:
                delta = (stock_data[-1]['close'] - first_day_price[symbol][1]) / first_day_price[symbol][1] * 100
                stock_profit[symbol] = delta
        #计算result里的平均涨幅
        total_profit = sum(stock_profit.values()) / len(stock_profit) if stock_profit else 0
        print(f"{len(stock_profit)}只股票, {start_date}~{end_date}, 平均涨幅: {total_profit:.2f}%")
        return result

    def get_stocks_during_delta(self, stock_list, start_date, end_date):
        """
        获取指定股票列表在某一时间段内的涨跌幅。
        stock_list: list of stock codes
        start_date: str, "YYYY-MM-DD"
        end_date: str, "YYYY-MM-DD"
        返回一个字典，键为股票代码，值为涨跌幅百分比。
        """
        #先用沪深300查询start_date~end_date区间内的实际交易日，取第一个和最后一个交易日为真正可用时间，
        #避免传入的起始/结束日期是节假日时查询无数据，提高效率
        h300_datas = history(symbol='SHSE.000300', frequency='1d', start_time=start_date, end_time=end_date,
                             fields='eob', adjust=ADJUST_POST, df=False)
        if h300_datas:
            eob_dates = sorted(d['eob'].strftime('%Y-%m-%d') for d in h300_datas)
            start_date = eob_dates[0]
            end_date = eob_dates[-1]
        result = {}
        symbols = []
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            symbols.append(symbol)
        datas = history(symbol=symbols, frequency='1d', start_time=start_date,  end_time=start_date, fields='symbol, open, close', adjust=ADJUST_POST, df= False)
        start_price = {}
        for data in datas:
            start_price[data['symbol']] = data['close']
        datas = history(symbol=symbols, frequency='1d', start_time=end_date,  end_time=end_date, fields='symbol, open, close', adjust=ADJUST_POST, df= False)
        end_price = {}
        nodata_count = 0
        no_start_price_count = 0
        no_end_price_count = 0
        for data in datas:
            end_price[data['symbol']] = data['close']
        absent_stocks = []
        absent_codes = {}
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            if symbol not in start_price or symbol not in end_price:
                absent_stocks.append(symbol)
                absent_codes[symbol] = stock_code
                continue
            delta = (end_price[symbol] - start_price[symbol]) / start_price[symbol] * 100
            result[stock_code] = delta
        try:
            #计算两个日期之间间隔的天数
            delta_days = (datetime.strptime(end_date, "%Y-%m-%d") - datetime.strptime(start_date, "%Y-%m-%d")).days
            if delta_days > 100:
                #实际交易日打71折
                delta_days = delta_days * 0.71
            #再次限制数据量500000，算出每次能获取的股票数量
            step_count = int(400000/delta_days)
            if step_count < len(absent_stocks):
                batch_count = len(absent_stocks)//step_count + 1
                print(f"数据太大分批获取，单次获取 {step_count}个股票， 批数为 {batch_count}, {start_date}~{end_date}-{len(absent_stocks)}只股票")
            #然后分批获取数据
            for ii in range(0, len(absent_stocks), int(step_count)):
                datas = history(symbol=absent_stocks[ii:ii+int(step_count)], frequency='1d', start_time=start_date,  end_time=end_date, fields='symbol, close', adjust=ADJUST_POST, df= False)
                for data in datas:
                    symbol = data['symbol']
                    if symbol not in start_price:
                        start_price[symbol] = data['close']
                    end_price[symbol] = data['close']
        except Exception as e:
            print("exception",len(absent_stocks), start_date, end_date,e)
            return result
        for symbol in absent_stocks:
            if symbol not in start_price and symbol not in end_price:
                nodata_count += 1
                continue
            delta = (end_price[symbol] - start_price[symbol]) / start_price[symbol] * 100
            result[absent_codes[symbol]] = delta
        if nodata_count > 50:
            print(f"共有 {nodata_count} 只股票在 {start_date}~{end_date} 时间段内没有数据。")
        #print(f"共有 {no_start_price_count} 只股票在 {start_date} 没有数据。")
        #print(f"共有 {no_end_price_count} 只股票在 {end_date} 没有数据。")
        return result

    def get_daily_profits(self, stock_list, start_date, end_date):
        """
        获取指定股票列表在某一时间段内的每日涨跌幅。
        stock_list: list of stock codes
        start_date: str, "YYYY-MM-DD"
        end_date: str, "YYYY-MM-DD"
        返回一个字典，键为股票代码，值为 {date: profit_percent}
        """
        result = {}
        symbols = []
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            symbols.append(symbol)
        
        # 获取整个区间的数据
        datas = history(symbol=symbols, frequency='1d', start_time=start_date, end_time=end_date, fields='symbol, close, eob', adjust=ADJUST_POST, df=False)
        
        # 按股票分组数据
        stock_data = {}
        for data in datas:
            symbol = data['symbol']
            if symbol not in stock_data:
                stock_data[symbol] = []
            stock_data[symbol].append(data)
        
        # 对每个股票计算每日涨幅
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            if symbol not in stock_data:
                continue
            data_list = sorted(stock_data[symbol], key=lambda x: x['eob'])
            daily_profits = {}
            prev_close = None
            for data in data_list:
                close = data['close']
                date_str = data['eob'].strftime('%Y-%m-%d')
                if prev_close is not None:
                    profit = (close - prev_close) / prev_close * 100
                    daily_profits[date_str] = profit
                prev_close = close
            result[stock_code] = daily_profits
        
        return result

    def get_stocks_today_delta(self, stock_list):
        """
        获取指定股票列表在当天的涨跌幅。
        stock_list: list of stock codes
        返回一个字典，键为股票代码，值为涨跌幅百分比。
        """
        #先往前取一段，看看最近的交易日是哪一天就用哪一天
        d1 = (datetime.now() - timedelta(days=20)).strftime('%Y-%m-%d')
        yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        history_data = history(symbol="SHSE.512800", frequency='1d', start_time=d1,  end_time=yesterday, fields='symbol, close, eob', adjust=ADJUST_PREV, df= False)
        print(f"最近的交易日是{history_data[-1]['eob'].strftime('%Y-%m-%d')}")
        yesterday = history_data[-1]["eob"].strftime('%Y-%m-%d')
        result = {}
        symbols = []
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            symbols.append(symbol)
        history_data = history(symbol=symbols, frequency='1d', start_time=yesterday,  end_time=yesterday, fields='symbol, close, eob', adjust=ADJUST_PREV, df= False)
        yesterday_close = {}
        for data in history_data:
            yesterday_close[data['symbol']] = data['close']
        #现在取今天的数据
        td = datetime.now().strftime('%Y-%m-%d')
        datas = datas = current(symbols=symbols,  fields='symbol, open, price')# history(symbol=symbols, frequency='1d', start_time=td,  end_time=td, fields='symbol, close, eob', adjust=ADJUST_PREV, df= False)
        for data in datas:
            symbol = data['symbol']
            price = data['price']
            if symbol in yesterday_close:
                yesterday_price = yesterday_close[symbol]
                delta = (price - yesterday_price) / yesterday_price * 100
                result[symbol] = delta
                print(f"股票代码: {symbol}, 昨收价格: {yesterday_price}, 当前价格: {price}, 涨跌幅: {delta:.2f}%")

        return result
        
    #计算指定股票列表在某一时间段内的涨跌幅
    def calculate_price_profit(self, stock_list, start_date, end_date, need_daily=False, stock_names=None):
        """
        计算指定股票列表在某一时间段内的涨跌幅。
        stock_list: list of stock codes
        start_date: str, "YYYY-MM-DD"
        end_date: str, "YYYY-MM-DD"
        返回平均涨幅
        """
        total_profit = 0
        win_count = 0
        stock_count = 0
        groupby_month_profit = {}
        groupby_month_profit2 = {}
        groupby_daily_profit = {}
        cc = -1
        for stock_code in stock_list:
            cc = cc + 1
            if start_date[stock_code]>= end_date[stock_code]:
                continue
            if stock_code.startswith("6") or stock_code.startswith("5"):
                stock = "SHSE." + stock_code
            else:
                stock = "SZSE." + stock_code
            data = history(symbol=stock, frequency='1d', start_time=start_date[stock_code],  end_time=end_date[stock_code], fields='symbol, open, close, eob', adjust=ADJUST_PREV, df= False)
            if len(data) < 1:
                print(f"股票代码: {stock_code}-{start_date[stock_code]} 到 {end_date[stock_code]} 无数据")
                continue
            start_price = data[0]['open']
            end_price = data[-1]['close']
            profit = (end_price - start_price) / start_price * 100
            stock_name = "none"
            if stock_names:
                stock_name=stock_names[cc]
            print(f"股票代码: {stock_code}{stock_name}=={start_date[stock_code]}-{end_date[stock_code]}, 起始价格: {start_price}, 结束价格: {end_price}, 涨跌幅: {profit:.2f}%")
            total_profit += profit
            stock_count = stock_count + 1
            if profit > 0:
                win_count += 1
            if need_daily:
                #统计按日涨跌幅
                start_price = data[0]['open']
                for i in range(0, len(data)):
                    date_str = data[i]['eob'].strftime("%Y-%m-%d")
                    end_price = data[i]['close']
                    day_profit = (end_price - start_price) / end_price * 100
                    if date_str not in groupby_daily_profit:
                        groupby_daily_profit[date_str] = [day_profit, 1]
                    else:
                        groupby_daily_profit[date_str][0] += day_profit
                        groupby_daily_profit[date_str][1] += 1
                    start_price = end_price

            #继续统计按月涨跌幅
            start_price = data[0]['open']
            start_date_str = data[0]['eob'].strftime("%Y-%m")
            start_date_str2 = data[0]['eob'].strftime("%Y-%m-%d")
            for i in range(1, len(data)+1):
                if i < len(data):
                    date_str = data[i]['eob'].strftime("%Y-%m")
                    if date_str == start_date_str:
                        continue
                end_price = data[i-1]['close']
                month_profit = (end_price - start_price) / start_price * 100
                
                if start_date_str not in groupby_month_profit:
                    groupby_month_profit[start_date_str] = [month_profit, 1, 0]
                    groupby_month_profit2[start_date_str] = {stock_code: month_profit}
                else:
                    groupby_month_profit[start_date_str][0] += month_profit
                    groupby_month_profit[start_date_str][1] += 1
                    groupby_month_profit2[start_date_str][stock_code] = month_profit
                if month_profit < 0:
                    groupby_month_profit[start_date_str][2] += 1
                start_price = end_price
                if i < len(data):
                    date_str = data[i]['eob'].strftime("%Y-%m")
                    start_date_str = date_str
        #打印按日统计的涨跌幅
        if need_daily:
            ds = ""
            daily_arr = sorted(groupby_daily_profit.items())
            for day, profit in daily_arr:
                ds = ds + f"{day}: {profit[0]/profit[1]:.2f}%, "
            print("按日统计涨跌幅: ", ds)
        #打印按月统计的涨跌幅
        month_arr = sorted(groupby_month_profit.items())
        ms = ""
        for month, profit in month_arr:
            ms = ms + f"{month}: {profit[0]/profit[1]:.2f}%=失败率{profit[2]*100/profit[1]:.2f}%, "
        print("按月统计涨跌幅: ", ms)
        avg_profit = total_profit / stock_count
        print(f"平均涨跌幅: {avg_profit:.2f}%, 赢的次数: {win_count}, {stock_count}")
        #统计本月涨跌幅最差的股票在下个月的表现
        month_arr2 = sorted(groupby_month_profit2.items())
        last_loser = []
        ms = ""
        for month, profit_map in month_arr2:
            if len(last_loser)>0:
                dic = []
                total_profit2 = 0
                total_count = 0
                for stock_code in last_loser:
                    if stock_code in profit_map:
                        profit2 = profit_map[stock_code]
                        total_profit2 += profit2
                        total_count += 1
                if total_count>0:
                    avg_profit2 = total_profit2 / total_count
                    ms = ms + f"{month} : {avg_profit2:.2f}%, "
            last_loser.clear()
            for stock_code, profit in profit_map.items():
                if profit < 0:
                    last_loser.append((stock_code))
        print(f"下月表现: ", ms)
        return avg_profit
    
    #计算指定股票列表在某一时间的平均市值
    def calculate_stock_mv(self, stock_list, start_date):
        """
        计算指定股票列表在某一时间的平均市值。
        stock_list: list of stock codes
        start_date: str, "YYYY-MM-DD"
        返回一个字典，键为股票代码，值为涨跌幅百分比。
        """
        total_mv = 0
        for stock_code in stock_list:
            if stock_code.startswith("6"):
                stock = "SHSE." + stock_code
            else:
                stock = "SZSE." + stock_code
            data = stk_get_daily_mktvalue_pt(symbols=stock, trade_date=start_date[stock_code],  fields='tot_mv', df= False)
            mv = data[0]['tot_mv']
            mv = mv / 100000000  #转换为亿元
            print(f"股票代码: {stock_code}-{start_date[stock_code]}, 市值: {mv}")
            total_mv += mv
        avg_mv = total_mv / len(stock_list)
        print(f"平均市值: {avg_mv:.2f} 亿元")
        return avg_mv

    #计算指定股票列表在某一时间的平均市值
    def calculate_stock_mv2(self, stock_list, end_date):
        """
        计算指定股票列表在某一时间的平均市值。
        stock_list: list of stock codes
        start_date: str, "YYYY-MM-DD"
        返回一个字典，键为股票代码，值为涨跌幅百分比。
        """
        total_mv = 0
        symbols = []
        for stock_code in stock_list:
            if stock_code.startswith("6"):
                stock = "SHSE." + stock_code
            else:
                stock = "SZSE." + stock_code
            symbols.append(stock)
        datas = stk_get_daily_mktvalue_pt(symbols=symbols, trade_date=end_date,  fields='tot_mv', df= False)
        for i in range(len(datas)):
            data = datas[i]
            mv = data['tot_mv']
            mv = mv / 100000000  #转换为亿元
            #print(f"股票代码: {data['symbol']}-{end_date}, 市值: {mv:.2f} 亿元")
            total_mv += mv
        avg_mv = total_mv / len(stock_list)
        #print(f"平均市值: {avg_mv:.2f} 亿元")
        return avg_mv
    
    def calculate_wpg(self, date):
        ret = stk_get_index_constituents(index="SHSE.000001", trade_date=date)
        ret = ret["symbol"].tolist()
        ret2 = stk_get_index_constituents(index="SZSE.399106", trade_date=date)
        ret2 = ret2["symbol"].tolist()
        ret.extend(ret2)
        #print("沪深市值股票总数=", len(ret), date)
        ret3 = get_symbols(1010, sec_type2=101001, symbols=ret, skip_st=True, trade_date=date, df=True)
        ret3 = ret3["symbol"].tolist()
        print("剔除ST后的股票数量=", len(ret3), date)
        # 剔除9和2开头的代码
        ret3 = [s for s in ret3 if not s.split('.')[-1].startswith(('9', '2'))]
        print("剔除9和2开头后的股票数量=", len(ret3), date)
        datas = stk_get_daily_mktvalue_pt(symbols=ret3, trade_date=date,  fields='tot_mv', df= False)
        mvs = {}
        for i in range(len(datas)):
            data = datas[i]
            mv = data['tot_mv']
            mvs[data['symbol']] = mv
        #按市值排序，保留key-value形式
        mvs = sorted(mvs.items(), key=lambda x: x[1], reverse=True)
        #print("市值排序后前10名：", mvs[-10:], date)
        #计算排行后400的总市值
        total_mv = 0
        n = 400
        for k,v in mvs[-n:]:
            total_mv += v
        avg_mv = total_mv / n / 100000000  #转换为亿元
        print(f"WPG后{n}平均市值: {avg_mv:.2f} 亿元", date)
        #print(f"第{n}名{mvs[-n+1][0]}市值=", mvs[-n+1][1]/100000000, "亿元", date)  
        return avg_mv

    def update_kzz_with_market_data(self):
        # 1. 读取kzz/all.json文件
        with open(KZZ_PATH, 'r', encoding='utf-8') as f:
            kzz_list = json.load(f)
        
        # 2. 获取所有可转债代码
        kzz_symbols = []
        for kzz in kzz_list:
            bond_id = kzz['bond_id']
            symbol = self.get_stock_symbol(bond_id)
            kzz_symbols.append(symbol)
        
        # 获取可转债对应的正股代码
        kzz_info = get_symbol_infos(sec_type1=1030, sec_type2=103001, symbols=kzz_symbols, df=False)
        kzz_to_stock = {}
        stock_symbols = []
        for info in kzz_info:
            kzz_symbol = info['symbol']
            underlying_symbol = info.get('underlying_symbol', '')
            kzz_to_stock[kzz_symbol] = underlying_symbol
            if underlying_symbol:
                stock_symbols.append(underlying_symbol)
        
        # 3. 调取current接口，一次性批量获取所有可转债和对应正股的当日行情
        all_symbols = list(set(kzz_symbols + stock_symbols))
        current_data = current(symbols=all_symbols, fields='symbol, price')
        
        current_price = {}
        for data in current_data:
            current_price[data['symbol']] = data['price']
        
        # 4. 调取history接口，一次性批量获取所有可转债和正股的前20日行情
        end_date = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
        start_date = (datetime.now() - timedelta(days=20)).strftime('%Y-%m-%d')
        history_data = history(symbol=all_symbols, frequency='1d', start_time=start_date, 
                              end_time=end_date, fields='symbol, close, eob', 
                              adjust=ADJUST_PREV, df=False)
        
        # 为每个股票取最后一天可用的收盘价
        last_close = {}
        prev_close = {}
        symbol_history = {}
        for data in history_data:
            symbol = data['symbol']
            if symbol not in symbol_history:
                symbol_history[symbol] = []
            symbol_history[symbol].append(data)
        
        for symbol, data_list in symbol_history.items():
            if data_list:
                # 按日期排序，取最后一个
                data_list.sort(key=lambda x: x['eob'])
                last_close[symbol] = data_list[-1]['close']
                if len(data_list) >= 2:
                    prev_close[symbol] = data_list[-2]['close']
        
        # 5. 计算转股溢价率、涨幅，并更新数据
        for kzz in kzz_list:
            bond_id = kzz['bond_id']
            kzz_symbol = self.get_stock_symbol(bond_id)
            stock_symbol = kzz_to_stock.get(kzz_symbol, '')
            
            # 获取可转债最新价
            kzz_price = current_price.get(kzz_symbol, 0)
            kzz['bond_price'] = round(kzz_price, 2) if kzz_price else None
            
            # 获取正股最新价
            stock_price = current_price.get(stock_symbol, 0)
            kzz['stock_price'] = round(stock_price, 2) if stock_price else None
            
            # 计算可转债涨幅
            kzz_last_close = last_close.get(kzz_symbol, 0)
            if kzz_price > 0 and kzz_last_close > 0 and abs(kzz_price - kzz_last_close) < 1e-6:
                # 非交易日/收盘后 current() 返回的就是最新收盘价，改用前一交易日收盘价计算涨跌幅
                kzz_last_close = prev_close.get(kzz_symbol, kzz_last_close)
            if kzz_last_close > 0 and kzz_price > 0:
                kzz['bond_change'] = round((kzz_price - kzz_last_close) / kzz_last_close * 100, 2)
            else:
                kzz['bond_change'] = None
            
            # 计算正股涨幅
            stock_last_close = last_close.get(stock_symbol, 0)
            if stock_price > 0 and stock_last_close > 0 and abs(stock_price - stock_last_close) < 1e-6:
                # 非交易日/收盘后 current() 返回的就是最新收盘价，改用前一交易日收盘价计算涨跌幅
                stock_last_close = prev_close.get(stock_symbol, stock_last_close)
            if stock_last_close > 0 and stock_price > 0:
                kzz['stock_change'] = round((stock_price - stock_last_close) / stock_last_close * 100, 2)
            else:
                kzz['stock_change'] = None
            
            # 计算转股溢价率
            try:
                convert_price = kzz.get('convert_price', '0')
                if convert_price == '':
                    convert_price = 0
                convert_price = float(convert_price)
            except Exception as e:
                print(f"Error converting convert_price: {e}")
                print(f"convert_price: {kzz}")
                raise e
            
            if convert_price > 0 and kzz_price > 0 and stock_price > 0:
                conversion_value = 100 / convert_price * stock_price
                premium_rate = (kzz_price - conversion_value) / conversion_value * 100
                kzz['premium_rate'] = round(premium_rate, 2)
            else:
                kzz['premium_rate'] = None

            # 现金负债比（来自本地最新资产负债表）
            stock_code = stock_symbol.split('.')[-1] if stock_symbol else str(kzz.get('stock_id') or '')
            kzz['cash_debt_ratio'] = get_cash_debt_ratio(stock_code)
        
        # 6. 重新写回all.json
        save_json_atomic(KZZ_PATH, kzz_list)
        
        print(f"{datetime.now()} 已更新 {len(kzz_list)} 只可转债数据")
        return kzz_list

    def download_stock_kline_data(self, stock_list, start_date=None, end_date=None):
        """
        下载指定股票列表的历史日线数据并保存到本地磁盘。
        支持增量更新，只下载本地没有的日期数据。
        
        stock_list: list of stock codes (如 ["600000", "000001"])
        start_date: str, "YYYY-MM-DD"，下载起始日期，默认为股票上市日期
        end_date: str, "YYYY-MM-DD"，下载结束日期，默认为当天
        
        存储格式：Parquet
        存储路径：stocks/kline/{市场}/{股票代码}.parquet
        字段：date(日期), close(收盘价), high(最高价), tot_mv(市值)
        """
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        
        base_dir = 'stocks/kline'
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')
        tail_start = (end_dt - timedelta(days=KLINE_FAST_TAIL_DAYS)).strftime('%Y-%m-%d')

        # 分流：只差最近几天的股票走批量接口；无本地文件或落后太多的逐只回补
        tail_items = []   # (code, symbol, last_date)
        fallback = []     # (stock_code)
        for stock_code in stock_list:
            symbol = self.get_stock_symbol(stock_code)
            code = symbol.split('.')[1]
            file_path = os.path.join(base_dir, code[:2], f"{code}.parquet")
            last_date = None
            if os.path.exists(file_path):
                try:
                    date_df = pd.read_parquet(file_path, columns=['date'])
                    if not date_df.empty:
                        last_date = str(date_df['date'].max())[:10]
                except Exception:
                    last_date = None
            if (not last_date or last_date < tail_start
                    or (start_date and start_date < tail_start)):
                fallback.append(stock_code)
            elif last_date < end_date:
                tail_items.append((code, symbol, last_date))

        print(f"K线下载: 共 {len(stock_list)} 只，批量增量 {len(tail_items)} 只，逐只回补 {len(fallback)} 只", flush=True)
        if tail_items:
            self._download_kline_tail(tail_items, end_date, base_dir)
        for stock_code in fallback:
            self._download_stock_kline_one(stock_code, start_date, end_date)

    def _download_kline_tail(self, tail_items, end_date, base_dir):
        """用多标的/截面接口批量补齐最近几天的K线，避免逐只三次请求"""
        code_next = {
            code: (datetime.strptime(last_date, '%Y-%m-%d') + timedelta(days=1)).strftime('%Y-%m-%d')
            for code, symbol, last_date in tail_items
        }
        symbol_by_code = {code: symbol for code, symbol, last_date in tail_items}
        min_start = min(code_next.values())

        # 1) 价格：history 支持多标的，按 500 只分批
        symbols = list(symbol_by_code.values())
        price_map = {}   # (code, date) -> (close, high)
        for i in range(0, len(symbols), 500):
            chunk = symbols[i:i + 500]
            price_data = history(
                symbol=chunk,
                frequency='1d',
                start_time=min_start,
                end_time=end_date,
                fields='symbol, close, high, eob',
                adjust=ADJUST_POST,
                df=False
            )
            for row in price_data or []:
                code = str(row['symbol']).split('.')[1]
                day = row['eob'].strftime('%Y-%m-%d') if hasattr(row['eob'], 'strftime') else str(row['eob'])[:10]
                price_map[(code, day)] = (row['close'], row['high'])

        trade_days = sorted({day for (_code, day) in price_map})
        if not trade_days:
            print("K线增量: 无新交易数据", flush=True)
            return

        # 2) 市值与估值：按交易日走截面接口
        mv_map = {}
        val_map = {}
        for day in trade_days:
            day_codes = [code for code in code_next if (code, day) in price_map]
            if not day_codes:
                continue
            for i in range(0, len(day_codes), 500):
                chunk_codes = day_codes[i:i + 500]
                chunk_symbols = [symbol_by_code[c] for c in chunk_codes]
                mv_data = stk_get_daily_mktvalue_pt(symbols=chunk_symbols, fields='tot_mv',
                                                    trade_date=day, df=False)
                for row in mv_data or []:
                    mv_map[(str(row['symbol']).split('.')[1], day)] = row.get('tot_mv')
                val_data = stk_get_daily_valuation_pt(symbols=chunk_symbols, fields='pe_ttm_cut,dy_lfy',
                                                      trade_date=day, df=False)
                for row in val_data or []:
                    val_map[(str(row['symbol']).split('.')[1], day)] = (row.get('pe_ttm_cut'), row.get('dy_lfy'))

        # 3) 按股票汇总后一次读改写
        new_by_code = {}
        for (code, day), (close, high) in price_map.items():
            if day < code_next.get(code, day):
                continue
            val = val_map.get((code, day)) or (None, None)
            new_by_code.setdefault(code, []).append({
                'date': day,
                'close': close,
                'high': high,
                'tot_mv': mv_map.get((code, day)),
                'pe_ttm_cut': val[0],
                'dy_lfy': val[1],
            })

        def merge_write(code, rows):
            file_path = os.path.join(base_dir, code[:2], f"{code}.parquet")
            add_df = pd.DataFrame(rows)
            if os.path.exists(file_path):
                existing = pd.read_parquet(file_path)
                cols = list(existing.columns) + [c for c in add_df.columns if c not in existing.columns]
                merged = pd.concat([existing, add_df], ignore_index=True).reindex(columns=cols)
            else:
                merged = add_df
            merged = merged.drop_duplicates(subset=['date'], keep='last')
            merged = merged.sort_values('date').reset_index(drop=True)
            merged.to_parquet(file_path, index=False)

        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(merge_write, code, rows) for code, rows in new_by_code.items()]
            for fut in futures:
                try:
                    fut.result()
                except Exception as e:
                    print(f"K线写回失败: {e}")
        print(f"K线增量: {len(trade_days)} 个交易日，写回 {len(new_by_code)} 只", flush=True)

    def _download_stock_kline_one(self, stock_code, start_date=None, end_date=None):
        """单只股票K线区间下载（首次全量/落后较多时使用）"""
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        
        base_dir = 'stocks/kline'
        
        if True:
            symbol = self.get_stock_symbol(stock_code)
            code = symbol.split('.')[1]
            code_prefix = code[:2]
            
            prefix_dir = os.path.join(base_dir, code_prefix)
            os.makedirs(prefix_dir, exist_ok=True)
            
            file_path = os.path.join(prefix_dir, f"{code}.parquet")
            
            last_date = None
            existing_df = None
            
            if os.path.exists(file_path):
                existing_df = pd.read_parquet(file_path)
                if not existing_df.empty:
                    last_date = existing_df['date'].max()
                    print(f"股票 {stock_code} 已有数据，最后日期: {last_date}")
            
            download_start_date = start_date
            if last_date:
                last_date_dt = datetime.strptime(last_date, '%Y-%m-%d')
                next_date = (last_date_dt + timedelta(days=1)).strftime('%Y-%m-%d')
                if download_start_date:
                    download_start_date = max(download_start_date, next_date)
                else:
                    download_start_date = next_date
            
            if download_start_date and download_start_date > end_date:
                print(f"股票 {stock_code} 数据已是最新，无需下载")
                return
            
            print(f"开始下载股票 {stock_code} 数据，日期范围: {download_start_date} ~ {end_date}")
            
            try:
                delta_days = (datetime.strptime(end_date, "%Y-%m-%d") - datetime.strptime(download_start_date, "%Y-%m-%d")).days
                max_days_per_batch = 1000
                
                all_price_dfs = []
                
                current_start = download_start_date
                while current_start <= end_date:
                    current_end_dt = datetime.strptime(current_start, "%Y-%m-%d") + timedelta(days=max_days_per_batch)
                    current_end = current_end_dt.strftime('%Y-%m-%d')
                    if current_end > end_date:
                        current_end = end_date
                    
                    if current_start > current_end:
                        break
                    
                    print(f"  分批获取: {current_start} ~ {current_end}")
                    
                    price_data = history(
                        symbol=symbol,
                        frequency='1d',
                        start_time=current_start,
                        end_time=current_end,
                        fields='symbol, close, high, eob',
                        adjust=ADJUST_POST,
                        df=False
                    )
                    
                    if price_data:
                        batch_df = pd.DataFrame(price_data)
                        batch_df['date'] = batch_df['eob'].apply(lambda x: x.strftime('%Y-%m-%d') if hasattr(x, 'strftime') else str(x)[:10])
                        batch_df = batch_df[['date', 'close', 'high']]
                        all_price_dfs.append(batch_df)
                    
                    current_start_dt = datetime.strptime(current_end, "%Y-%m-%d") + timedelta(days=1)
                    current_start = current_start_dt.strftime('%Y-%m-%d')
                
                if not all_price_dfs:
                    print(f"股票 {stock_code} 在 {download_start_date} ~ {end_date} 期间无价格数据")
                    return
                
                price_df = pd.concat(all_price_dfs, ignore_index=True)
                
                mv_data = stk_get_daily_mktvalue(
                    symbol=symbol,
                    fields='tot_mv',
                    start_date=download_start_date,
                    end_date=end_date,
                    df=False
                )
                
                if mv_data:
                    mv_df = pd.DataFrame(mv_data)
                    mv_df['date'] = mv_df['trade_date']
                    mv_df = mv_df[['date', 'tot_mv']]
                    
                    merged_df = pd.merge(price_df, mv_df, on='date', how='left')
                else:
                    merged_df = price_df
                    merged_df['tot_mv'] = None
                
                val_data = stk_get_daily_valuation(
                    symbol=symbol,
                    fields='pe_ttm_cut,dy_lfy',
                    start_date=download_start_date,
                    end_date=end_date,
                    df=False
                )
                
                if val_data:
                    val_df = pd.DataFrame(val_data)
                    val_df['date'] = val_df['trade_date']
                    val_df = val_df[['date', 'pe_ttm_cut', 'dy_lfy']]
                    
                    merged_df = pd.merge(merged_df, val_df, on='date', how='left')
                else:
                    merged_df['pe_ttm_cut'] = None
                    merged_df['dy_lfy'] = None
                
                if existing_df is not None:
                    merged_df = pd.concat([existing_df, merged_df], ignore_index=True)
                    merged_df = merged_df.drop_duplicates(subset=['date'], keep='last')
                
                merged_df = merged_df.sort_values('date').reset_index(drop=True)
                
                merged_df.to_parquet(file_path, index=False)
                
                print(f"股票 {stock_code} 数据已保存，共 {len(merged_df)} 条记录")
                
            except Exception as e:
                print(f"下载股票 {stock_code} 数据失败: {e}")

    def download_st_history(self, stock_list=None, start_date=None, end_date=None):
        """更新历史 ST 标记（掘金 is_st 字段），维护本地缓存 stocks/st_history.json

        日常增量：按交易日拉取全市场 ST 名单（每交易日每交易所 1 次调用）。
        首次补齐：缓存未覆盖 2015 年起时，按股票调用 get_history_symbol 补齐
        完整历史（约十余分钟，仅一次；中断后下次自动继续）。补齐后回测直接
        读本地缓存，不再联网。
        stock_list 仅为调用参数兼容，实际同步全市场。
        """
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        cache_file = os.path.join('stocks', 'st_history.json')
        cache = {}
        if os.path.exists(cache_file):
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    cache = json.load(f)
            except Exception as e:
                print(f"读取 ST 缓存失败: {e}")

        meta = cache.get('_meta') or {}
        if meta.get('end'):
            sync_start = (datetime.strptime(meta['end'], '%Y-%m-%d') + timedelta(days=1)).strftime('%Y-%m-%d')
        else:
            # 首次建立全局覆盖：从已有最新覆盖日开始，避免漏掉当天
            ends = [v.get('end', '') for k, v in cache.items()
                    if k != '_meta' and isinstance(v, dict) and v.get('end')]
            sync_start = max(ends) if ends else (start_date or ST_BACKFILL_START)

        if sync_start <= end_date:
            self._sync_st_days(cache, cache_file, sync_start, end_date)
        else:
            print("ST 数据已是最新")

        # 首次补齐 2015 年以来的完整历史，补齐后回测无需再联网
        if not meta.get('start') or meta['start'] > ST_BACKFILL_START:
            self.backfill_st_history(cache, cache_file, end_date)

    def _sync_st_days(self, cache, cache_file, sync_start, end_date):
        """按交易日增量拉取全市场 ST 名单，写入缓存"""
        meta = cache.get('_meta') or {}
        print(f"开始更新 ST 数据: {sync_start} ~ {end_date}")
        exchanges = ['SHSE', 'SZSE', 'BJSE']
        cur = datetime.strptime(sync_start, '%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')
        updated_days = 0
        first_ok = last_ok = None
        while cur <= end_dt:
            if cur.weekday() >= 5:
                cur += timedelta(days=1)
                continue
            day = cur.strftime('%Y-%m-%d')
            day_st = set()
            has_data = False
            for ex in exchanges:
                try:
                    records = get_symbols(1010, 0, exchanges=[ex], skip_suspended=False,
                                          skip_st=False, trade_date=day)
                except Exception as e:
                    if ex != 'BJSE':
                        print(f"获取 {day} {ex} ST 数据失败: {e}")
                    continue
                if records:
                    has_data = True
                for r in records:
                    if r.get('is_st'):
                        day_st.add(r['symbol'])
            if has_data:
                for sym in day_st:
                    ent = cache.get(sym) or {'start': day, 'end': day, 'st': []}
                    ent['start'] = min(ent.get('start', day), day)
                    ent['end'] = max(ent.get('end', day), day)
                    if day not in ent['st']:
                        ent['st'].append(day)
                    cache[sym] = ent
                updated_days += 1
                if first_ok is None:
                    first_ok = day
                last_ok = day
            cur += timedelta(days=1)

        if last_ok is None:
            print("ST 数据更新跳过: 区间内无交易日数据")
            return
        meta['start'] = min(meta.get('start', first_ok), first_ok)
        meta['end'] = last_ok
        cache['_meta'] = meta
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(cache, f, ensure_ascii=False)
        except Exception as e:
            print(f"保存 ST 缓存失败: {e}")
            return
        print(f"ST 数据更新完成: {updated_days} 个交易日，缓存 {len(cache) - 1} 只")

    def _fetch_symbol_st(self, symbol, start, end):
        """拉取单只股票在区间内的全部 ST 日期"""
        recs = get_history_symbol(symbol, start, end)
        return [str(r.get('trade_date', ''))[:10] for r in recs if r.get('is_st')]

    def backfill_st_history(self, cache, cache_file, end_date):
        """按股票补齐 2015 年以来的 ST 历史（仅补缓存未覆盖的股票）

        每 200 只落盘一次；只要有股票失败就不更新 _meta 覆盖起点，
        下次运行会继续补齐，避免把缺失数据误判为“非 ST”。
        """
        todo = []
        for path in sorted(glob.glob(os.path.join('stocks', 'kline', '*', '*.parquet'))):
            code = os.path.basename(path)[:-8]
            if len(code) != 6 or code[0] not in ('6', '0', '3'):
                continue
            sym = self.get_stock_symbol(code)
            ent = cache.get(sym) or {}
            if (ent.get('start') or '') <= ST_BACKFILL_START and (ent.get('end') or '') >= end_date:
                continue
            todo.append(sym)
        if not todo:
            meta = cache.get('_meta') or {}
            if (meta.get('start') or '') != ST_BACKFILL_START:
                meta['start'] = ST_BACKFILL_START
                meta['end'] = max(meta.get('end') or '', end_date)
                cache['_meta'] = meta
                with open(cache_file, 'w', encoding='utf-8') as f:
                    json.dump(cache, f, ensure_ascii=False)
            print("ST 历史已完整覆盖 2015 年至今")
            return

        print(f"ST 历史补齐开始: {len(todo)} 只股票（{ST_BACKFILL_START} ~ {end_date}），约需十余分钟")
        fails = []
        done = 0
        with ThreadPoolExecutor(max_workers=ST_BACKFILL_WORKERS) as ex:
            futs = {ex.submit(self._fetch_symbol_st, sym, ST_BACKFILL_START, end_date): sym for sym in todo}
            for fut in as_completed(futs):
                sym = futs[fut]
                done += 1
                try:
                    dates_st = fut.result()
                except Exception as e:
                    fails.append(sym)
                    print(f"ST 历史补齐失败 {sym}: {e}")
                    continue
                ent = cache.get(sym) or {}
                merged = set(ent.get('st') or []) | set(dates_st)
                cache[sym] = {
                    'start': ST_BACKFILL_START,
                    'end': max(end_date, ent.get('end') or ''),
                    'st': sorted(merged),
                }
                if done % 200 == 0:
                    print(f"ST 历史补齐 {done}/{len(todo)}")
                    with open(cache_file, 'w', encoding='utf-8') as f:
                        json.dump(cache, f, ensure_ascii=False)

        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False)
        if fails:
            print(f"ST 历史补齐未完成: {len(fails)} 只失败，下次继续")
            return
        meta = cache.get('_meta') or {}
        meta['start'] = ST_BACKFILL_START
        meta['end'] = max(meta.get('end') or '', end_date)
        cache['_meta'] = meta
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False)
        print(f"ST 历史补齐完成: 覆盖 {ST_BACKFILL_START} ~ {meta['end']}，缓存 {len(cache) - 1} 只")

    def download_valuation_history(self, stock_list=None, start_date=None, end_date=None):
        """下载估值指标全字段日频数据，维护本地缓存 stocks/valuation/{代码前两位}/{代码}.parquet

        参考 ST 历史的处理方式：首次从 VALUATION_BACKFILL_START 全量下载，
        之后每天按每只股票本地最新日期增量下载，已是最新的股票直接跳过。
        stk_get_daily_valuation 单次最多 20 个字段，35 个字段分两批请求后按日期合并。

        stock_list: 6 位股票代码列表，None 时取本地 kline 目录下的全部股票
        """
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        if start_date is None:
            start_date = VALUATION_BACKFILL_START
        if stock_list is None:
            stock_list = self._list_local_kline_codes()

        base_dir = os.path.join('stocks', 'valuation')
        total = len(stock_list)
        print(f"估值指标下载开始: {total} 只，日期范围 {start_date} ~ {end_date}", flush=True)

        # 按本地最新日期分流：只差最近几天的股票走截面接口按日期批量补；
        # 无本地文件或落后超过 VALUATION_FAST_TAIL_DAYS 的股票逐只回补历史
        tail_start = (datetime.strptime(end_date, '%Y-%m-%d')
                      - timedelta(days=VALUATION_FAST_TAIL_DAYS)).strftime('%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')
        need_by_date = {}   # 交易日 -> {股票代码: symbol}
        fallback = []       # 需要逐只区间下载的股票
        for stock_code in stock_list:
            stock_code = str(stock_code).zfill(6)
            file_path = os.path.join(base_dir, stock_code[:2], f"{stock_code}.parquet")
            last_date = None
            if os.path.exists(file_path):
                try:
                    date_df = pd.read_parquet(file_path, columns=['date'])
                    if not date_df.empty:
                        last_date = str(date_df['date'].max())[:10]
                except Exception:
                    last_date = None
            if not last_date or last_date < tail_start:
                fallback.append(stock_code)
                continue
            cur = datetime.strptime(last_date, '%Y-%m-%d') + timedelta(days=1)
            while cur <= end_dt:
                need_by_date.setdefault(cur.strftime('%Y-%m-%d'), {})[stock_code] = self.get_stock_symbol(stock_code)
                cur += timedelta(days=1)

        print(f"估值指标: 截面增量 {total - len(fallback)} 只（待补 {len(need_by_date)} 个日期），"
              f"逐只回补 {len(fallback)} 只", flush=True)

        # 1) 截面接口按日期批量拉取，按股票汇总新增行
        new_by_code = {}
        for day in sorted(need_by_date):
            symbols = list(need_by_date[day].values())
            day_parts = []
            for i in range(0, len(VALUATION_FIELDS), VALUATION_FIELD_BATCH):
                batch_fields = VALUATION_FIELDS[i:i + VALUATION_FIELD_BATCH]
                data = stk_get_daily_valuation_pt(symbols=symbols, fields=','.join(batch_fields),
                                                  trade_date=day, df=False)
                if not data:
                    continue
                batch_df = pd.DataFrame(data)
                keep = ['symbol'] + [f for f in batch_fields if f in batch_df.columns]
                day_parts.append(batch_df[keep])
            if not day_parts:
                continue
            day_df = day_parts[0]
            for part in day_parts[1:]:
                day_df = pd.merge(day_df, part, on='symbol', how='outer')
            for record in day_df.to_dict('records'):
                code = str(record.pop('symbol')).split('.')[1]
                record['date'] = day
                new_by_code.setdefault(code, []).append(record)
            print(f"估值指标: {day} 截面获取 {len(day_df)} 只", flush=True)

        # 2) 写回本地：每只股票只读写一次
        def merge_write(code, new_rows):
            file_path = os.path.join(base_dir, code[:2], f"{code}.parquet")
            add_df = pd.DataFrame(new_rows)
            if os.path.exists(file_path):
                existing = pd.read_parquet(file_path)
                cols = list(existing.columns) + [c for c in add_df.columns if c not in existing.columns]
                merged = pd.concat([existing, add_df], ignore_index=True).reindex(columns=cols)
            else:
                merged = add_df
            merged = merged.drop_duplicates(subset=['date'], keep='last')
            merged = merged.sort_values('date').reset_index(drop=True)
            merged.to_parquet(file_path, index=False)

        with ThreadPoolExecutor(max_workers=VALUATION_WORKERS) as executor:
            futures = [executor.submit(merge_write, code, rows) for code, rows in new_by_code.items()]
            for fut in futures:
                try:
                    fut.result()
                except Exception as e:
                    print(f"估值指标写回失败: {e}")

        # 3) 历史缺口较大的股票逐只区间下载
        done = 0
        with ThreadPoolExecutor(max_workers=VALUATION_WORKERS) as executor:
            futures = {
                executor.submit(self._download_one_valuation, code, start_date, end_date, base_dir): code
                for code in fallback
            }
            for fut in as_completed(futures):
                code = futures[fut]
                done += 1
                try:
                    fut.result()
                except Exception as e:
                    print(f"估值指标下载失败 {code}: {e}")
                if done % 200 == 0:
                    print(f"估值指标回补进度 {done}/{len(fallback)}", flush=True)
        print(f"估值指标下载完成: 截面 {len(new_by_code)} 只，回补 {done}/{len(fallback)}", flush=True)

    def _list_local_kline_codes(self):
        """列出本地 kline 目录下已有的 6 位股票代码"""
        codes = []
        for path in sorted(glob.glob(os.path.join('stocks', 'kline', '*', '*.parquet'))):
            code = os.path.basename(path)[:-8]
            if len(code) == 6:
                codes.append(code)
        return codes

    def _download_one_valuation(self, stock_code, start_date, end_date, base_dir):
        """下载单只股票的估值指标全字段数据，增量追加到本地 Parquet"""
        stock_code = str(stock_code).zfill(6)
        symbol = self.get_stock_symbol(stock_code)
        code = symbol.split('.')[1]

        file_path = os.path.join(base_dir, code[:2], f"{code}.parquet")
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        existing_df = None
        last_date = None
        if os.path.exists(file_path):
            existing_df = pd.read_parquet(file_path)
            if not existing_df.empty:
                last_date = existing_df['date'].max()

        download_start = start_date
        if last_date:
            next_date = (datetime.strptime(last_date, '%Y-%m-%d') + timedelta(days=1)).strftime('%Y-%m-%d')
            download_start = max(start_date, next_date)
        if download_start > end_date:
            return

        merged = None
        for i in range(0, len(VALUATION_FIELDS), VALUATION_FIELD_BATCH):
            batch_fields = VALUATION_FIELDS[i:i + VALUATION_FIELD_BATCH]
            val_data = stk_get_daily_valuation(
                symbol=symbol,
                fields=','.join(batch_fields),
                start_date=download_start,
                end_date=end_date,
                df=False
            )
            if not val_data:
                continue
            batch_df = pd.DataFrame(val_data)
            batch_df['date'] = batch_df['trade_date']
            keep = ['date'] + [f for f in batch_fields if f in batch_df.columns]
            batch_df = batch_df[keep]
            if merged is None:
                merged = batch_df
            else:
                merged = pd.merge(merged, batch_df, on='date', how='outer')

        if merged is None or merged.empty:
            return

        if existing_df is not None and not existing_df.empty:
            merged = pd.concat([existing_df, merged], ignore_index=True)
            merged = merged.drop_duplicates(subset=['date'], keep='last')

        merged = merged.sort_values('date').reset_index(drop=True)
        merged.to_parquet(file_path, index=False)

    def download_finance_tables(self, stock_list=None, start_date=None, end_date=None, table_dirs=None, stall_exit=False):
        """下载四张财务报表（利润表/现金流量表/财务主要指标/财务衍生指标）到本地 Parquet

        参考估值指标的处理方式：首次从 FINANCE_BACKFILL_START 全量下载，之后按每只股票
        本地最新报告期增量下载；尚未到下一报告期截止日的股票直接跳过。
        报表口径为合并口径（data_type=None：有调整用 102，否则退 101/100）。
        存储路径：stocks/finance/{lrb|xjllb|zyzb|yszb}/{代码前两位}/{代码}.parquet

        table_dirs: 需要下载的表目录列表，None 表示全部四张表
        """
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        if start_date is None:
            start_date = FINANCE_BACKFILL_START
        if stock_list is None:
            stock_list = self._list_local_kline_codes()
        tables = [t for t in FINANCE_TABLES if not table_dirs or t['dir'] in table_dirs]
        if not tables:
            print("财务报表下载跳过: 未匹配到表名", flush=True)
            return

        base_dir = os.path.join('stocks', 'finance')
        # 先在主线程顺序判断每只股票是否需要下载，避免并发读取大量 Parquet 造成卡顿
        tasks = []
        skipped = 0
        seen_codes = set()
        for code in stock_list:
            code = str(code).zfill(6)
            if code in seen_codes:
                continue
            seen_codes.add(code)
            if len(seen_codes) % 5000 == 0:
                print(f"财务报表预检 {len(seen_codes)} 只...", flush=True)
            symbol = self.get_stock_symbol(code)
            local_code = symbol.split('.')[1]
            for table in tables:
                file_path = os.path.join(base_dir, table['dir'], local_code[:2], f"{local_code}.parquet")
                stock_start = self._finance_stock_start(file_path, start_date)
                if stock_start is None:
                    skipped += 1
                    continue
                tasks.append((code, table, stock_start))

        total = len(tasks)
        print(f"财务报表下载开始: {len(seen_codes)} 只 × {len(tables)} 张表，待下载 {total} 个任务，"
              f"已是最新跳过 {skipped} 个，日期范围 {start_date} ~ {end_date}", flush=True)
        if total == 0:
            print("财务报表下载完成: 无需下载", flush=True)
            return
        done = 0
        last_progress = [time.time()]

        def _watchdog():
            while True:
                time.sleep(30)
                idle = time.time() - last_progress[0]
                if idle > FINANCE_STALL_TIMEOUT:
                    print(f"财务报表下载卡死: 已 {int(idle)} 秒无任务完成，退出进程以便自动重启", flush=True)
                    os._exit(2)

        if stall_exit:
            threading.Thread(target=_watchdog, daemon=True).start()
        with ThreadPoolExecutor(max_workers=FINANCE_WORKERS) as executor:
            futures = {
                executor.submit(self._download_one_finance_table, code, table, stock_start, end_date, base_dir): (code, table)
                for code, table, stock_start in tasks
            }
            for fut in as_completed(futures):
                code, table = futures[fut]
                done += 1
                last_progress[0] = time.time()
                try:
                    fut.result()
                except Exception as e:
                    print(f"{table['name']}下载失败 {code}: {e}", flush=True)
                if done % 1000 == 0:
                    print(f"财务报表下载进度 {done}/{total}", flush=True)
        print(f"财务报表下载完成: {done}/{total}", flush=True)

    def _finance_stock_start(self, file_path, start_date):
        """返回该报表应下载的起始日期；None 表示本地已是最新，无需下载"""
        if not os.path.exists(file_path):
            return start_date
        try:
            dates = pd.read_parquet(file_path, columns=['rpt_date'])['rpt_date']
        except Exception:
            return start_date
        if dates.empty:
            return start_date
        latest_dt = datetime.strptime(str(dates.max())[:10], '%Y-%m-%d').date()
        quarter_ends = [
            datetime(latest_dt.year, 3, 31).date(),
            datetime(latest_dt.year, 6, 30).date(),
            datetime(latest_dt.year, 9, 30).date(),
            datetime(latest_dt.year, 12, 31).date(),
        ]
        next_end = next((q for q in quarter_ends if q > latest_dt),
                        datetime(latest_dt.year + 1, 3, 31).date())
        # 尚未到下一报告期截止日，不会产生新报告期
        if datetime.now().date() < next_end:
            return None
        return (latest_dt + timedelta(days=1)).strftime('%Y-%m-%d')

    def _download_one_finance_table(self, stock_code, table, stock_start, end_date, base_dir):
        """下载单只股票的单张财务报表，按 (rpt_date, rpt_type) 去重后追加到本地 Parquet"""
        stock_code = str(stock_code).zfill(6)
        symbol = self.get_stock_symbol(stock_code)
        code = symbol.split('.')[1]
        fields = table['fields']

        file_path = os.path.join(base_dir, table['dir'], code[:2], f"{code}.parquet")
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        existing_df = None
        existing_keys = set()
        if os.path.exists(file_path):
            existing_df = pd.read_parquet(file_path)
            if not existing_df.empty:
                existing_keys = set(zip(existing_df['rpt_date'].astype(str),
                                        existing_df['rpt_type'].astype(int)))

        merged = {}
        for i in range(0, len(fields), FINANCE_FIELD_BATCH):
            chunk = fields[i:i + FINANCE_FIELD_BATCH]
            ret = table['func'](
                symbol, ','.join(chunk), rpt_type=None, data_type=FINANCE_DATA_TYPE,
                start_date=stock_start, end_date=end_date, df=False)
            if not ret:
                continue
            for rec in ret:
                rpt_date = str(rec.get('rpt_date') or '')[:10]
                rpt_type_v = int(rec.get('rpt_type') or 0)
                key = (rpt_date, rpt_type_v)
                item = merged.get(key)
                if item is None:
                    raw_dt = rec.get('data_type')
                    item = {
                        'rpt_date': rpt_date,
                        'rpt_type': rpt_type_v,
                        'data_type': int(raw_dt) if raw_dt is not None else None,
                        'pub_date': str(rec.get('pub_date') or '')[:10],
                    }
                    merged[key] = item
                for field_name in chunk:
                    item[field_name] = None if pd.isna(rec.get(field_name)) else rec.get(field_name)

        if not merged:
            return
        new_items = [v for k, v in merged.items() if k not in existing_keys]
        if not new_items:
            return

        new_df = pd.DataFrame(new_items)
        if existing_df is not None and not existing_df.empty:
            out = pd.concat([existing_df, new_df], ignore_index=True)
            out = out.drop_duplicates(subset=['rpt_date', 'rpt_type'], keep='last')
        else:
            out = new_df
        out = out.sort_values(['rpt_date', 'rpt_type']).reset_index(drop=True)
        base_cols = ['rpt_date', 'rpt_type', 'data_type', 'pub_date']
        cols = base_cols + [f for f in fields if f in out.columns]
        out = out[[c for c in cols if c in out.columns]]
        out.to_parquet(file_path, index=False)


def get_cash_debt_ratio(stock_code):
    """从本地最新资产负债表计算现金负债比(保留1位小数)
    公式: (货币资金+交易性金融资产+其他流动资产) /
          (短期借款+应交税费+其他应付款合计+一年内到期的非流动负债+长期借款+应付债券)
    本地无数据或分母为0时返回None
    """
    if not stock_code:
        return None
    stock_code = str(stock_code).zfill(6)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stocks', 'finance', 'zzfzb',
                        stock_code[:2], stock_code + '.json')
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            records = json.load(f)
    except Exception:
        return None
    if not records:
        return None
    # 取报告期最新的一条
    latest = max(records, key=lambda r: (str(r.get('rpt_date') or ''), int(r.get('rpt_type') or 0)))

    def num(key):
        val = latest.get(key)
        if isinstance(val, (int, float)) and val == val:
            return float(val)
        return 0.0

    numerator = num('mny_cptl') + num('trd_fin_ast') + num('oth_cur_ast')
    denominator = (num('sht_ln') + num('tax_pay') + num('ttl_oth_pay')
                   + num('ncur_liab_one_y') + num('lt_ln') + num('bnd_pay'))
    if denominator == 0:
        return None
    return round(numerator / denominator, 1)
