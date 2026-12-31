# coding=utf-8
import json
import os
import tempfile
import time

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
KZZ_PATH = os.path.join(PROJECT_ROOT, 'kzz', 'all.json')


def save_json_atomic(path, data, retries=3):
    """原子保存 JSON。相对路径以项目根目录为准，替换失败时保留原文件并抛出异常。"""
    abs_path = path if os.path.isabs(path) else os.path.join(PROJECT_ROOT, path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', dir=os.path.dirname(abs_path),
            prefix=os.path.basename(abs_path) + '.', suffix='.tmp', delete=False
        ) as f:
            tmp_path = f.name
            f.write(text)
        # Windows 读取句柄可能暂时阻止替换，关闭临时文件后再尝试。
        for attempt in range(max(1, retries)):
            try:
                os.replace(tmp_path, abs_path)
                tmp_path = None
                return
            except OSError:
                if attempt + 1 >= retries:
                    raise
                time.sleep(0.1 * (attempt + 1))
    finally:
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
