from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.views import Selection

from .educational_results import load_results


RESULT_SUFFIXES = {
    ".csv",
    ".json",
    ".log",
    ".txt",
    ".png",
    ".svg",
    ".xml",
    ".parquet",
    ".xlsx",
}

BRAND = "0F766E"
BRAND_DARK = "134E4A"
BRAND_LIGHT = "CCFBF1"
ACCENT = "D97706"
WHITE = "FFFFFF"
LIGHT_GREY = "F3F4F6"

def result_files(run_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in run_dir.rglob("*")
        if path.is_file()
        and path.suffix.lower() in RESULT_SUFFIXES
        and path.name != "status.json"
    )


def metrics_summary(run_dir: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {"general": {}, "transports": [], "customers": []}
    taxi_path = run_dir / "simfleet_metrics_taxi.json"
    customer_path = run_dir / "simfleet_metrics_taxicustomer.json"

    if taxi_path.exists():
        data = _read_json(taxi_path)
        summary["general"]["transports"] = data.get("GeneralMetrics", {})
        summary["transports"] = list(
            _agent_group(data, ("ElectricTaxiAgent", "TaxiAgent")).values()
        )

    if customer_path.exists():
        data = _read_json(customer_path)
        summary["general"]["customers"] = data.get("GeneralMetrics", {})
        summary["customers"] = list(
            _agent_group(data, ("TaxiCustomerAgent",)).values()
        )

    return summary


def results_workbook_filename(run_dir: Path) -> str:
    status = _read_json(run_dir / "status.json")
    scenario = status.get("scenario_name") or status.get("project_name") or "simulation"
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", str(scenario)).strip("_")
    return f"simfleet_results_{safe_name or 'simulation'}_{run_dir.name}.xlsx"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    return value if isinstance(value, dict) else {}


def _agent_group(data: dict[str, Any], names: tuple[str, ...]) -> dict[str, Any]:
    for name in names:
        value = data.get(name)
        if isinstance(value, dict):
            return value
    return {}


class WorkbookUnavailable(ValueError):
    """The educational presentation model is not safe to export."""


def _put(sheet, row, col, value, fmt=None):
    cell = sheet.cell(row, col)
    cell.value = value
    if isinstance(value, str):
        # All scenario labels and agent names are literal text, never formulas.
        cell.data_type = 's'
    if fmt and isinstance(value, (int, float)) and not isinstance(value, bool):
        # Keep small positive values visibly distinct from true zero, without changing the cell value.
        cell.number_format = ('0.0E+00' if fmt == DEC and 0 < abs(value) < 0.01 else fmt)
    cell.font = Font(name='Calibri', size=11, color='243B3A')
    cell.alignment = Alignment(vertical='center', wrap_text=True)
    return cell


def _band(sheet, row, title, width, *, main=False, col=1):
    sheet.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col+width-1)
    c = _put(sheet, row, col, title)
    c.fill = PatternFill('solid', fgColor=BRAND_DARK if main else BRAND_LIGHT)
    c.font = Font(name='Calibri', size=15 if main else 11, bold=True,
                  color=WHITE if main else BRAND_DARK)
    sheet.row_dimensions[row].height = 28 if main else 22


def _note(sheet, row, text, width, height=24, warning=False, col=1):
    sheet.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col+width-1)
    c = _put(sheet, row, col, text)
    c.fill = PatternFill('solid', fgColor='FEF3C7' if warning else WHITE)
    c.font = Font(name='Calibri', size=10, color='92400E' if warning else '536563')
    sheet.row_dimensions[row].height = height


def _setup(sheet, widths, title, *, freeze_row=None, zoom=90):
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = zoom
    sheet.sheet_format.defaultRowHeight = 17
    for i, w in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    _band(sheet, 1, title, len(widths), main=True)
    # Set freeze once; use only the existing pane and a valid active cell.
    # Reassigning freeze_panes appends stale selections in openpyxl.
    if freeze_row is not None:
        cell = f'A{freeze_row}'
        sheet.freeze_panes = cell
        sheet.sheet_view.selection = [Selection(pane='bottomLeft', activeCell=cell, sqref=cell)]
    else:
        sheet.sheet_view.selection = [Selection(activeCell='A1', sqref='A1')]


def _table(sheet, start, headers, rows, formats, name=None, *, col=1, header_height=28):
    for i, label in enumerate(headers, col):
        c = _put(sheet, start, i, label)
        c.fill = PatternFill('solid', fgColor=BRAND)
        c.font = Font(name='Calibri', size=10, bold=True, color=WHITE)
    sheet.row_dimensions[start].height = header_height
    for r, values in enumerate(rows, start+1):
        for i, (value, fmt) in enumerate(zip(values, formats), col):
            c = _put(sheet, r, i, value, fmt)
            if (r-start) % 2 == 0:
                c.fill = PatternFill('solid', fgColor=LIGHT_GREY)
        sheet.row_dimensions[r].height = 19
    end = start + len(rows)
    if name and rows:
        ref = f'{get_column_letter(col)}{start}:{get_column_letter(col+len(headers)-1)}{end}'
        table = Table(displayName=name, ref=ref)
        table.tableStyleInfo = TableStyleInfo(name=None, showFirstColumn=False,
                                               showLastColumn=False, showRowStripes=False,
                                               showColumnStripes=False)
        sheet.add_table(table)
    return end


DEC = '0.00'
OBS = DEC
INT = '0'


def _summary(sheet, outcome, status):
    m = outcome['model']; c = m['context']; k = m['kpis']; q = m['quality']
    _setup(sheet, [34,14,17,10,10,3,33,14,17,10,10], 'Multi-Agent Simulator - Results', zoom=85)
    _note(sheet, 2, '1 simulated minute = 4.3 execution seconds. Observed times are equivalent simulated minutes.', 11, 19)
    _band(sheet, 4, 'A. Run information', 11)
    policy = {'S1':'Minimum Estimated Time', 'S2':'Minimum Workload', 'S3':'Epsilon Constraint'}[c['policy']]
    left = [
        ('Project', status.get('project_name') or 'Unsaved scenario', None),
        ('Scenario', status.get('scenario_name') or 'Untitled simulation', None),
        ('Policy', c['policy']+' - '+policy, None),
        ('Time tolerance (sim. min)', c['epsilon_time_min'] if c['policy']=='S3' and c['time_constraint_enabled'] else ('Disabled' if c['policy']=='S3' else 'Not applicable'), OBS),
        ('Workload tolerance (sim. min)', c['epsilon_workload_min'] if c['policy']=='S3' else 'Not applicable', OBS),
        ('Configured transports', c['configured_transport_count'], INT),
        ('Configured customers', c['configured_customer_count'], INT),
        ('Maximum time (sim. min)', c['max_time_sim_min'], DEC),
    ]
    right = [
        ('Studio run ID', outcome['studio_run_id'], None),
        ('Core run ID', c['core_run_id'], None),
        ('Process status', outcome['process_status'] or 'Unknown', None),
        ('Statistics status', outcome['state'], None),
        ('Comparison ready', 'Yes' if outcome['comparison_ready'] else 'No', None),
        ('Statistical data complete', 'Yes' if q['data_complete'] else 'No', None),
        ('Demand complete', 'Yes' if q['demand_complete'] else 'No', None),
        ('Statistics consistent', 'Yes' if q['statistics_consistent'] else 'No', None),
    ]
    for start, entries in [(1,left),(7,right)]:
        for r,(label,value,fmt) in enumerate(entries,5):
            _put(sheet,r,start,label).font=Font(name='Calibri',size=10,bold=True,color=BRAND_DARK)
            sheet.merge_cells(start_row=r,start_column=start+1,end_row=r,end_column=start+4)
            _put(sheet,r,start+1,value,fmt)
            sheet.row_dimensions[r].height=21
    # Use two short columns of results rather than one long vertical report.
    _band(sheet,14,'B. Main comparison KPIs',5)
    headers=['Indicator','Value','Unit','Valid N','Eligible N']
    def row(label,key,unit,id):
        cov=m['coverage'].get(id,{})
        return [label,k[key],unit,cov.get('valid_count'),cov.get('eligible_count')]
    main=[row('Completed customers','completed_customer_count','customers','K01'),row('Completion rate','completion_rate_percent','%','K01'),row('Mean estimated pickup time','mean_estimated_pickup_time_min','sim. min','K02'),row('Mean waiting time','mean_waiting_time_equiv_min','equiv. sim. min','K03'),row('Total workload','total_workload_min','sim. min','K05'),row('Final workload range','workload_range_min','sim. min','K06'),row('Empty distance','empty_distance_km','km','K08')]
    _table(sheet,15,headers,main,[None,DEC,None,INT,INT],header_height=22)
    sheet['B16'].number_format=INT
    sheet['B17'].number_format='0.00'
    _band(sheet,14,'C. Additional results',5,col=7)
    _table(sheet,15,headers,[row('Mean total customer time','mean_total_time_equiv_min','equiv. sim. min','K04'),row('Total distance','total_distance_km','km','K07')],[None,DEC,None,INT,INT],col=7,header_height=22)
    _band(sheet,19,'D. Tolerance reference values (this run)',5,col=7)
    refs=m['tolerance_references']; t=refs['additional_time']; w=refs['workload_difference']
    _table(sheet,20,['Statistic','Δ Time (sim. min)','Δ Workload (sim. min)'],[[label,t[key],w[key]] for label,key in [('Mean','mean_min'),('Median','median_min'),('Minimum','min_min'),('Maximum','max_min'),('N','count')]], [None,OBS,OBS],col=7,header_height=29)
    for col in ['H','I']: sheet[f'{col}25'].number_format=INT
    _note(sheet,24,'Coverage: valid N / eligible N. Blank = not available or not applicable; never zero.',5,29)
    _note(sheet,26, f"First valid multi-candidate evaluation per customer; strict conflicts only (N = {refs['strict_tradeoff_count']}). " + ('No contrastive observations available.' if not refs['strict_tradeoff_count'] else 'References are not input tolerances.'),5,34,not refs['strict_tradeoff_count'],col=7)
    _note(sheet,28,'; '.join(outcome['warnings']) if outcome['warnings'] else 'Results are consistent and the configured demand is complete. Workload and distances include completed movements only.',11,36 if outcome['warnings'] else 22,bool(outcome['warnings']))


def build_results_workbook(run_dir: Path) -> bytes:
    """Export exactly one educational run. Values come solely from ST03."""
    from .educational_results import read_json, ContractError
    try:
        status = read_json(run_dir/'status.json')
    except ContractError as exc:
        raise WorkbookUnavailable('Invalid or missing run status.') from exc
    if status.get('id') != run_dir.name:
        raise WorkbookUnavailable('Run status identity does not match the run directory.')
    # No export without a known terminal process status.
    if status.get('status') not in ('completed','failed','stopped'):
        raise WorkbookUnavailable('The simulation has no terminal process status.')
    outcome = load_results(run_dir, status['status'], require_config=True)
    if outcome['state'] not in ('valid','incomplete') or outcome['model'] is None:
        raise WorkbookUnavailable('Educational results are not available for export: '+outcome['state'])
    return _render_workbook(outcome, status)


def _render_workbook(outcome: dict, status: dict) -> bytes:
    m=outcome['model']; k=m['kpis']
    wb=Workbook(); overview=wb.active; overview.title='Summary'
    _summary(overview,outcome,status)
    t=wb.create_sheet('Transports'); _setup(t,[29,13,17,17,17,3,30,17],'Transports - Final Results',freeze_row=5)
    _note(t,2,'Workload and distances include completed pickup and delivery movements only.',8,19)
    _band(t,3,'A. Results by transport',5)
    _band(t,3,'B. Fleet total',2,col=7)
    keys=['transport_id','completed_services','workload_min','total_distance_km','empty_distance_km']
    end=_table(t,4,['Truck','Services','Workload (sim. min)','Distance (km)','Empty (km)'],[[r[x] for x in keys] for r in m['transports']],[None,INT,DEC,DEC,DEC],'FinalTransports')
    service_total = k['completed_customer_count'] if all(r['completed_services'] is not None for r in m['transports']) and sum(r['completed_services'] for r in m['transports']) == k['completed_customer_count'] else None
    totals_end=_table(t,4,['Indicator','Value'],[['Completed services',service_total],['Total workload (sim. min)',k['total_workload_min']],['Total distance (km)',k['total_distance_km']],['Empty distance (km)',k['empty_distance_km']]],[None,DEC],col=7)
    t['H5'].number_format=INT
    _note(t,max(end,totals_end)+2,'Run: '+outcome['studio_run_id']+' | Statistics: '+outcome['state'],8,21,outcome['state']!='valid')
    s=wb.create_sheet('Transport Statistics'); _setup(s,[29,10,10,10,10,7,3,29,10,10,10,10,7],'Transport Statistics',freeze_row=5,zoom=85)
    _note(s,2,'Valid candidates before policy filters. N counts candidate evaluations, not services.',13,19)
    def stat_table(col,key,title,name):
        _band(s,3,title,6,col=col)
        return _table(s,4,['Truck','Mean','Median','Min','Max','N'],[[r['transport_id']]+[r[key][x] for x in ['mean_min','median_min','min_min','max_min','count']] for r in m['transport_statistics']],[None,DEC,DEC,DEC,DEC,INT],name,col=col,header_height=24)
    end=stat_table(1,'estimated_pickup_time','A. Estimated pickup time (sim. min)','EstimatedPickupTime')
    stat_table(8,'observed_workload','B. Observed accumulated workload (sim. min)','ObservedWorkload')
    _note(s,end+2,'Both tables use the same candidate observations. These are not final workloads. Blank statistics with N = 0 indicate no observations.',13,24)
    _note(s,end+3,'Run: '+outcome['studio_run_id']+' | Statistics: '+outcome['state'],13,21,outcome['state']!='valid')
    u=wb.create_sheet('Customers'); _setup(u,[28,28,18,22,22,17],'Customers - Service Results',freeze_row=5)
    _note(u,2,'ETA is nominal simulated time. Waiting and total times are equivalent simulated times derived from execution events.',6,22)
    _note(u,3,'Run: '+outcome['studio_run_id']+' | Statistics: '+outcome['state']+' | Blank = unavailable',6,21,outcome['state']!='valid')
    keys=['customer_id','transport_id','estimated_pickup_time_min','waiting_time_equiv_min','total_time_equiv_min','status']
    _table(u,4,['Customer','Truck','ETA (sim. min)','Waiting (equiv. sim. min)','Total (equiv. sim. min)','Status'],[[r[x] for x in keys] for r in m['customers']],[None,None,DEC,OBS,OBS,None],'CustomerResults')
    wb.active=0
    buffer=io.BytesIO(); wb.save(buffer); return buffer.getvalue()
