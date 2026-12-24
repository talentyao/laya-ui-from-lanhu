# -*- coding: utf-8 -*-
"""LayaAir 工程根目录探测（各脚本共用，避免四处重复实现）。"""
import os


def default_project():
    """LayaAir 工程根目录：优先 $LAYA_PROJECT，其次从当前目录向上找含 assets/atlas 的目录。"""
    p = os.environ.get("LAYA_PROJECT")
    if p:
        return p
    cur = os.getcwd()
    while True:
        if os.path.isdir(os.path.join(cur, "assets", "atlas")):
            return cur
        nxt = os.path.dirname(cur)
        if nxt == cur:
            return os.getcwd()
        cur = nxt
