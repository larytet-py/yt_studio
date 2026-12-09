#!/usr/bin/env python3
"""
Weekly Realized Gain Report
Parses IBKR brokerage statement CSVs to generate a one-page PDF report.

Usage:
    python weekly_gain_report.py realized.csv [activity_daily.csv ...] [--output report.pdf] [--png]
"""

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------

def parse_ibkr_csv(filepath):
    """Parse IBKR multi-section CSV. Returns dict: section -> list of row dicts."""
    result = {}
    section_headers = {}
    with open(filepath, newline='', encoding='utf-8') as f:
        for row in csv.reader(f):
            if len(row) < 2:
                continue
            section, row_type = row[0], row[1]
            if row_type == 'Header':
                section_headers[section] = row[2:]
                result.setdefault(section, [])
            elif row_type == 'Data':
                headers = section_headers.get(section)
                if headers is not None:
                    result.setdefault(section, []).append(dict(zip(headers, row[2:])))
                elif len(row) >= 4:
                    # No Header seen: treat col2/col3 as Field Name / Field Value
                    result.setdefault(section, []).append(
                        {'Field Name': row[2], 'Field Value': row[3]}
                    )
    return result


def get_statement_info(sections):
    """Return (account_id, period_str) from Statement / Account Information sections."""
    account = ''
    period = ''
    for row in sections.get('Statement', []):
        name = row.get('Field Name', '')
        val = row.get('Field Value', '')
        if name == 'Period':
            period = val
    for row in sections.get('Account Information', []):
        name = row.get('Field Name', '')
        val = row.get('Field Value', '')
        if name == 'Account' and not account:
            account = val
    return account, period


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def parse_dt(date_str):
    """Parse IBKR 'YYYY-MM-DD, HH:MM:SS' or 'YYYY-MM-DD' date string."""
    for fmt in ('%Y-%m-%d, %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return None


def fmt_date(dt):
    """Format datetime as 'Aug 28'."""
    return dt.strftime('%b %-d') if dt else ''


def fmt_money(val):
    """Format float as '$1,234.56'."""
    return f'${val:,.2f}'


def parse_float(s):
    try:
        return float(s.replace(',', ''))
    except (ValueError, AttributeError):
        return 0.0


def describe_action(code, qty_f):
    """Infer human-readable action from IBKR trade code."""
    c = code.upper()
    if 'EP' in c:
        return 'Expired'
    if 'A' in c and 'C' in c:
        return 'Assigned / closed'
    if 'A' in c and 'O' in c:
        return 'Assigned open'
    if 'C' in c:
        return 'Closed'
    if c == 'O':
        return 'Opened (sold)' if qty_f < 0 else 'Opened (bought)'
    return code


# ---------------------------------------------------------------------------
# PDF generation
# ---------------------------------------------------------------------------

def build_pdf(output_pdf, trades, pending, net_realized, week_label, account, period):
    from reportlab.lib.pagesizes import letter
    from reportlab.lib import colors
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

    styles = getSampleStyleSheet()

    HEADER_COLOR = colors.HexColor('#1a3a5c')
    ACCENT_COLOR = colors.HexColor('#2a6496')
    GAIN_COLOR   = colors.HexColor('#1a7a3e')
    LOSS_COLOR   = colors.HexColor('#a02020')
    PENDING_HDR  = colors.HexColor('#4a4a6a')
    ALT_ROW      = colors.HexColor('#eef3f8')

    body = ParagraphStyle('Body', parent=styles['Normal'], fontSize=9, leading=13,
                          textColor=colors.HexColor('#222222'))
    footer_style = ParagraphStyle('Footer', parent=styles['Normal'], fontSize=7.5,
                                  textColor=colors.grey, alignment=TA_CENTER)
    section_hdr = ParagraphStyle('SecHdr', parent=body, fontSize=10, textColor=HEADER_COLOR,
                                 spaceBefore=2, spaceAfter=4, fontName='Helvetica-Bold')

    def money_para(val):
        col = GAIN_COLOR if val > 0 else (LOSS_COLOR if val < 0 else colors.black)
        sign = '+' if val > 0 else ''
        return Paragraph(
            f'<b><font color="{col.hexval()}">{sign}${val:,.2f}</font></b>',
            ParagraphStyle('MP', parent=body, alignment=TA_CENTER),
        )

    doc = SimpleDocTemplate(str(output_pdf), pagesize=letter,
                            leftMargin=0.65*inch, rightMargin=0.65*inch,
                            topMargin=0.55*inch, bottomMargin=0.5*inch)
    story = []

    # Title
    story.append(Paragraph('Weekly Realized Gain Report',
        ParagraphStyle('T', parent=styles['Heading1'], fontSize=16, textColor=HEADER_COLOR,
                       spaceAfter=4, alignment=TA_CENTER)))
    acct_label = f'Account {account}' if account else ''
    story.append(Paragraph(f'Week of {week_label}  |  {acct_label}',
        ParagraphStyle('S', parent=styles['Normal'], fontSize=10, textColor=ACCENT_COLOR,
                       spaceAfter=2, alignment=TA_CENTER)))
    story.append(Spacer(1, 10))

    # Summary box
    net_col = GAIN_COLOR if net_realized >= 0 else LOSS_COLOR
    summary_data = [[
        Paragraph('<b>Net Realized P/L</b>', body),
        Paragraph(f'<b>${net_realized:,.2f}</b>',
            ParagraphStyle('NP', parent=body, fontSize=13, textColor=net_col, alignment=TA_CENTER)),
        Paragraph('<b>Closed positions</b>', body),
        Paragraph(f'<b>{len(trades)}</b>',
            ParagraphStyle('NC', parent=body, fontSize=13, textColor=HEADER_COLOR, alignment=TA_CENTER)),
        Paragraph('<b>Report period</b>', body),
        Paragraph(period, body),
    ]]
    stbl = Table(summary_data, colWidths=[1.3*inch, 1.1*inch, 1.4*inch, 0.6*inch, 1.1*inch, 1.65*inch])
    stbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#dce8f5')),
        ('GRID',       (0, 0), (-1, -1), 0.5, colors.HexColor('#b0c8e0')),
        ('VALIGN',     (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING',   (0, 0), (-1, -1), 8),
    ]))
    story.append(stbl)
    story.append(Spacer(1, 14))

    # Realized trades table
    col_widths = [0.62*inch, 1.85*inch, 2.0*inch, 0.52*inch, 0.62*inch, 1.05*inch]
    rows = [['Date', 'Symbol / Contract', 'Action', 'Qty', 'Price', 'Realized P/L']]
    for t in trades:
        rows.append([t['date'], t['symbol'], t['action'], t['qty'], t['price'],
                     money_para(t['realized'])])
    rows.append(['', '',
                 Paragraph('<b>TOTAL</b>', ParagraphStyle('Tot', parent=body, alignment=TA_RIGHT)),
                 '', '', money_para(net_realized)])

    rtbl = Table(rows, colWidths=col_widths, repeatRows=1)
    rtbl.setStyle(TableStyle([
        ('BACKGROUND',    (0, 0), (-1, 0), HEADER_COLOR),
        ('TEXTCOLOR',     (0, 0), (-1, 0), colors.white),
        ('FONTNAME',      (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE',      (0, 0), (-1, 0), 9),
        ('ALIGN',         (0, 0), (-1, 0), 'CENTER'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, ALT_ROW]),
        ('BACKGROUND',    (0, -1), (-1, -1), colors.HexColor('#d0e8d0')),
        ('FONTNAME',      (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('GRID',          (0, 0), (-1, -1), 0.4, colors.HexColor('#c0c8d4')),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING',    (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING',   (0, 0), (-1, -1), 6),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 6),
        ('FONTSIZE',      (0, 1), (-1, -1), 8.5),
    ]))

    story.append(Paragraph(f'Realized Trades  ({week_label})', section_hdr))
    story.append(rtbl)
    story.append(Spacer(1, 14))

    # Pending positions table
    story.append(Paragraph('Positions Opened This Week  (pending realization)',
        ParagraphStyle('PH', parent=section_hdr, textColor=PENDING_HDR)))
    pcol_widths = [0.62*inch, 1.85*inch, 2.25*inch, 0.52*inch, 1.02*inch]
    prows = [['Date', 'Symbol / Contract', 'Action', 'Qty', 'Avg Price']]
    for p in pending:
        prows.append([p['date'], p['symbol'], p['action'], p['qty'], p['price']])
    ptbl = Table(prows, colWidths=pcol_widths, repeatRows=1)
    ptbl.setStyle(TableStyle([
        ('BACKGROUND',    (0, 0), (-1, 0), PENDING_HDR),
        ('TEXTCOLOR',     (0, 0), (-1, 0), colors.white),
        ('FONTNAME',      (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE',      (0, 0), (-1, 0), 9),
        ('ALIGN',         (0, 0), (-1, 0), 'CENTER'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f0f0f8')]),
        ('GRID',          (0, 0), (-1, -1), 0.4, colors.HexColor('#c4c4d4')),
        ('VALIGN',        (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING',    (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING',   (0, 0), (-1, -1), 6),
        ('RIGHTPADDING',  (0, 0), (-1, -1), 6),
        ('FONTSIZE',      (0, 1), (-1, -1), 8.5),
        ('TEXTCOLOR',     (0, 1), (-1, -1), colors.HexColor('#555555')),
    ]))
    story.append(ptbl)
    story.append(Spacer(1, 12))

    story.append(Paragraph(
        f'Source: IBKR Activity Statement {period}  |  Generated by weekly_gain_report.py',
        footer_style))
    doc.build(story)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description='Generate IBKR weekly realized gain PDF report')
    parser.add_argument('csv_files', nargs='+',
                        help='IBKR CSV statement files (e.g. realized.csv "activity daily.csv")')
    parser.add_argument('--output', '-o', default=None,
                        help='Output PDF path (default: weekly_gain_report.pdf next to first input)')
    parser.add_argument('--png', action='store_true',
                        help='Also screenshot the PDF first page as PNG')
    args = parser.parse_args()

    # Parse and merge all CSV files
    all_sections = {}
    all_trades = []
    for filepath in args.csv_files:
        p = Path(filepath)
        if not p.exists():
            print(f'Error: file not found: {filepath}', file=sys.stderr)
            sys.exit(1)
        sections = parse_ibkr_csv(p)
        all_trades.extend(sections.get('Trades', []))
        for k, v in sections.items():
            # Prefer non-empty section data over empty placeholder
            if k not in all_sections or (not all_sections[k] and v):
                all_sections[k] = v

    # Deduplicate by (Symbol, Date/Time, Quantity, Code)
    seen = set()
    unique_trades = []
    for row in all_trades:
        key = (row.get('Symbol', ''), row.get('Date/Time', ''),
               row.get('Quantity', ''), row.get('Code', ''))
        if key not in seen:
            seen.add(key)
            unique_trades.append(row)

    # Separate realized vs pending
    realized_raw, pending_raw = [], []
    for row in unique_trades:
        if row.get('DataDiscriminator', 'Order') not in ('Order', ''):
            continue
        pl = parse_float(row.get('Realized P/L', '0'))
        code = row.get('Code', '')
        qty_f = parse_float(row.get('Quantity', '0'))
        symbol = row.get('Symbol', '').strip()
        if not symbol:
            continue
        if pl != 0:
            realized_raw.append(row)
        elif 'O' in code.upper() and qty_f != 0:
            pending_raw.append(row)

    realized_raw.sort(key=lambda r: parse_dt(r.get('Date/Time', '')) or datetime.min)
    pending_raw.sort(key=lambda r: parse_dt(r.get('Date/Time', '')) or datetime.min)

    def make_trade_dict(row, include_pl=True):
        dt = parse_dt(row.get('Date/Time', ''))
        qty_f = parse_float(row.get('Quantity', '0'))
        price_f = parse_float(row.get('T. Price', '0'))
        code = row.get('Code', '')
        d = {
            'date': fmt_date(dt),
            'symbol': row.get('Symbol', ''),
            'action': describe_action(code, qty_f),
            'qty': f'{qty_f:+,.0f}',
            'price': fmt_money(price_f),
        }
        if include_pl:
            d['realized'] = parse_float(row.get('Realized P/L', '0'))
        return d

    trades = [make_trade_dict(r) for r in realized_raw]
    pending = [make_trade_dict(r, include_pl=False) for r in pending_raw]
    net_realized = sum(t['realized'] for t in trades)

    # Account and period info
    account, period = get_statement_info(all_sections)

    # Week label from date range of realized trades
    dates = [parse_dt(r.get('Date/Time', '')) for r in realized_raw]
    dates = [d for d in dates if d]
    if dates:
        d0, d1 = min(dates), max(dates)
        if d0.date() == d1.date():
            week_label = d0.strftime('%b %-d, %Y')
        else:
            week_label = f"{d0.strftime('%b %-d')} - {d1.strftime('%b %-d, %Y')}"
    else:
        week_label = period

    # Output paths
    first_input = Path(args.csv_files[0])
    output_pdf = Path(args.output) if args.output else first_input.parent / 'weekly_gain_report.pdf'
    output_png = output_pdf.with_suffix('.png')

    # Print summary
    print(f'Week:              {week_label}')
    print(f'Account:           {account}')
    print(f'Statement period:  {period}')
    print(f'Realized trades:   {len(trades)}')
    print(f'Net realized P/L:  ${net_realized:+,.2f}')
    print()
    for t in trades:
        sign = '+' if t['realized'] > 0 else ''
        print(f"  {t['date']:8}  {t['symbol']:30}  {sign}${t['realized']:,.2f}")
    print()

    # Build PDF
    build_pdf(output_pdf, trades, pending, net_realized, week_label, account, period)
    print(f'PDF saved: {output_pdf}')

    # Screenshot
    if args.png:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(output_pdf))
        bitmap = pdf[0].render(scale=2.5)
        bitmap.to_pil().save(str(output_png))
        pdf.close()
        print(f'PNG saved: {output_png}')


if __name__ == '__main__':
    main()
