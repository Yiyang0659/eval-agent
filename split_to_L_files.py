"""
读取 SalesAgent数据闭环评测题目.xlsx（含 L1~L5 五个 sheet），
拆分为 5 个独立 Excel 文件保存到同目录，并修正 L2 表头。
"""
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import os

SRC  = r"D:\wy_liuxiaoyang\Desktop\数据闭环测试\SalesAgent数据闭环评测题目.xlsx"
OUTD = r"D:\wy_liuxiaoyang\Desktop\数据闭环测试"

# ── 样式 ──────────────────────────────────────────────────────────────────
def make_styles():
    hfont  = Font(name="Arial", bold=True, size=11, color="FFFFFF")
    hfill  = PatternFill("solid", fgColor="366092")
    afill  = PatternFill("solid", fgColor="D9E1F2")
    wrap   = Alignment(wrap_text=True, vertical="top")
    center = Alignment(horizontal="center", vertical="top", wrap_text=True)
    thin   = Side(style="thin", color="B8CCE4")
    bdr    = Border(left=thin, right=thin, top=thin, bottom=thin)
    dfont  = Font(name="Arial", size=10)
    return hfont, hfill, afill, wrap, center, bdr, dfont

# ── 列宽映射（按列索引 1-based）─────────────────────────────────────────
def col_width(ncols, col_idx, sheet_type):
    """根据字段类型返回合适列宽"""
    # 通用: ID=14, 难度=10, query=40, response/history=58, 预期命中=14, 备注=62, 场景=14
    defaults = {1:14, 2:10, 3:40, 4:58, 5:14, 6:62, 7:14}
    return defaults.get(col_idx, 14)

# ── 写出单个 sheet 到独立 Excel ──────────────────────────────────────────
def write_sheet(src_ws, out_path, sheet_name, fixed_headers=None):
    """
    src_ws      : 源 worksheet（openpyxl）
    out_path    : 输出文件路径
    sheet_name  : 输出 sheet 名称
    fixed_headers: dict {col_idx(1-based): new_header} 用于修正表头
    """
    hfont, hfill, afill, wrap, center, bdr, dfont = make_styles()

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name

    max_row = src_ws.max_row
    max_col = src_ws.max_column

    for ri in range(1, max_row + 1):
        for ci in range(1, max_col + 1):
            src_val = src_ws.cell(ri, ci).value
            # 修正表头
            if ri == 1 and fixed_headers and ci in fixed_headers:
                src_val = fixed_headers[ci]

            c = ws.cell(ri, ci, src_val)
            c.border = bdr

            if ri == 1:
                c.font  = hfont
                c.fill  = hfill
                c.alignment = center
                ws.column_dimensions[get_column_letter(ci)].width = col_width(max_col, ci, sheet_name)
                ws.row_dimensions[1].height = 22
            else:
                c.font = dfont
                fill = afill if ri % 2 == 0 else None
                if fill:
                    c.fill = fill
                # 居中列：ID(1), 难度(2), 预期命中(5), 场景(7)
                c.alignment = center if ci in (1, 2, 5, 7) else wrap
                ws.row_dimensions[ri].height = 60

    wb.save(out_path)
    print(f"Saved: {out_path}  ({max_row-1} rows)")

# ── 主逻辑 ────────────────────────────────────────────────────────────────
def main():
    src_wb = load_workbook(SRC)

    sheet_configs = [
        # (源sheet索引, 输出文件名, 输出sheet名, 修正表头dict)
        (0, "L1-SalesAgent评测数据.xlsx", "L1-语义召回检测",  None),
        (1, "L2-SalesAgent评测数据.xlsx", "L2-困惑信号检测",  {5: "预期命中L2"}),  # 修正L2表头
        (2, "L3-SalesAgent评测数据.xlsx", "L3-报错信号检测",  None),
        (3, "L4-SalesAgent评测数据.xlsx", "L4-空搜结果检测",  None),
        (4, "L5-SalesAgent评测数据.xlsx", "L5-技术异常检测",  None),
    ]

    for src_idx, fname, sheet_name, fixed_hdr in sheet_configs:
        src_ws   = src_wb.worksheets[src_idx]
        out_path = os.path.join(OUTD, fname)
        write_sheet(src_ws, out_path, sheet_name, fixed_hdr)

    print("\n全部完成！")

if __name__ == "__main__":
    main()
