import unittest
from types import SimpleNamespace

import numpy as np
import wpg_backtest as w


class MomentumTests(unittest.TestCase):
    def setUp(self):
        p = np.full((4, 70), 10.)
        self.data = SimpleNamespace(close=p, close_ff=p, codes=['600001']*4,
                                    dates=list(range(70)), symbols=list('ABCD'))
        self.pools = {t: np.arange(4) for t in range(70)}

    def test_signal_precedes_execution(self):
        p = self.data.close
        p[:, 60] = [10, 11, 12, 13]
        p[:, 61] = [14, 13, 12, 11]
        orders = w._momentum_orders(self.data, self.pools, 61, 69, 5)
        for key in w.MOMENTUM:
            self.assertEqual(list(orders[key]), [61, 66])
        self.assertEqual(orders['s8'][61].tolist(), [3, 2, 1, 0])
        self.assertEqual(len(orders['s11'][66]), 4)
        self.assertEqual(len(orders['s15'][66]), 4)

    def test_skip_and_acceleration(self):
        p = self.data.close
        p[:, 55] = [10, 11, 12, 13]
        p[:, 60] = [14, 13, 12, 11]
        orders = w._momentum_orders(self.data, self.pools, 61, 61, 5)
        self.assertEqual(orders['s9'][61].tolist(), [3, 2, 1, 0])
        self.assertEqual(orders['s14'][61].tolist(), [0, 1, 2, 3])

    def test_surge_rules(self):
        p = self.data.close
        p[:, 55] = [15, 12, 13, 14]
        p[:, 59] = [13, 15, 12, 11]
        p[:, 60] = [14, 13, 12, 11]
        cand = [(0, i) for i in range(4)]
        expected = {'s5_1': [3, 2, 0, 1], 's5_2': [0, 1, 2, 3],
                    's5_3': [1, 0], 's5_4': [0, 1]}
        for key, ids in expected.items():
            self.assertEqual(w._surge_candidates(self.data, 60, cand, key).tolist(), ids)
        p[:] = 10 * np.exp(np.arange(4)[:, None] * np.arange(70) * .001)
        self.assertEqual(w._surge_candidates(self.data, 60, cand, 's5_5').tolist(), [2, 3])

    def test_limit_and_st_replacement(self):
        self.data.close[0, 61:] = 11
        self.data.close[2, 63] = 10.5
        orders = {61: np.arange(4)}
        result = w.strat_momentum(self.data, 61, 63, orders, 1, 0, {'B': {62, 63}, 'A': {62}})
        self.assertEqual(result[3], [1, 1, 1])
        self.assertAlmostEqual(result[2], w.INIT_CASH * 1.05)

    def test_missing_history_and_zero_vol(self):
        orders = w._momentum_orders(self.data, self.pools, 10, 61, 51)
        for key in w.MOMENTUM:
            self.assertFalse(orders[key][10].size)
        for key in ['s11', 's15']:
            self.assertFalse(orders[key][61].size)

    def test_invalid_count(self):
        with self.assertRaises(ValueError):
            w.run_backtest('2025-01-01', '2025-02-01', mom_count=21, mom_pool=20)
