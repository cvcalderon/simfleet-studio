"""Read-only consumer of the frozen SimFleet educational JSON contract 1.0.

This module projects existing metrics; it does not calculate simulation KPIs.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .configuration import TIME_SCALE, S1, S2, S3

FILES = {
    'summary': 'simfleet_metrics_summary.json',
    'transports': 'simfleet_metrics_taxi.json',
    'customers': 'simfleet_metrics_taxicustomer.json',
    'fleetmanager': 'simfleet_metrics_fleetmanager.json',
    'events': 'simfleet_events.json',
}
UNITS = {'estimated_pickup_time': 'nominal_seconds', 'workload': 'nominal_seconds',
         'observed_time': 'execution_seconds', 'distance': 'metres',
         'completion_rate': 'proportion'}
STAT_KEYS = ('mean', 'median', 'min', 'max')
ACTIVE = {'starting', 'running', 'stopping'}
TERMINAL = {'completed', 'failed', 'stopped'}


class ContractError(ValueError):
    pass


def require(condition: bool, path: str) -> None:
    if not condition:
        raise ContractError(path)


def obj(value: Any, path: str) -> dict:
    require(isinstance(value, dict), path)
    return value


def arr(value: Any, path: str) -> list:
    require(isinstance(value, list), path)
    return value


def field(d: dict, key: str, path: str) -> Any:
    require(key in d, f'{path}.{key}: missing')
    return d[key]


def number(value: Any, path: str, nullable: bool = False) -> float | int | None:
    if value is None and nullable:
        return None
    try:
        valid = type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        valid = False
    require(valid, path)
    return value


def count(value: Any, path: str, nullable: bool = False) -> int | None:
    if value is None and nullable:
        return None
    require(type(value) is int and value >= 0, path)
    return value


def boolean(value: Any, path: str) -> bool:
    require(type(value) is bool, path)
    return value


def text(value: Any, path: str, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    require(isinstance(value, str) and bool(value.strip()), path)
    return value


def same(a: Any, b: Any) -> bool:
    if type(a) in (int, float) and type(b) in (int, float):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-7)
    return a == b


def convert(value: float | None, divisor: float) -> float | None:
    return None if value is None else value / divisor


def _pairs(pairs: list) -> dict:
    d = {}
    for key, value in pairs:
        require(key not in d, 'duplicate JSON key')
        d[key] = value
    return d


def _constant(_: str) -> None:
    raise ContractError('non-finite JSON constant')


def _finite_tree(value: Any) -> None:
    if type(value) in (float, int):
        try:
            require(math.isfinite(value), 'non-finite JSON number')
        except OverflowError:
            raise ContractError('non-finite JSON number') from None
    elif isinstance(value, dict):
        for item in value.values():
            _finite_tree(item)
    elif isinstance(value, list):
        for item in value:
            _finite_tree(item)


def read_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=_pairs,
                       parse_constant=_constant)
        _finite_tree(d)
        return obj(d, 'root')
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        # Do not echo arbitrary file contents, keys or credentials in the API.
        raise ContractError(f'{path.name}: unreadable or invalid JSON') from exc


def stats(d: Any, path: str) -> dict:
    d = obj(d, path)
    n = count(field(d, 'count', path), path + '.count')
    values = {k: number(field(d, k+'_s', path), path+'.'+k+'_s', True) for k in STAT_KEYS}
    require(all(v is None for v in values.values()) if not n else
            all(v is not None for v in values.values()), path + ': null/count mismatch')
    if n:
        require(values['min'] <= values['median'] <= values['max'] and
                values['min'] - 1e-7 <= values['mean'] <= values['max'] + 1e-7,
                path + ': invalid range')
    return {'count': n, **{k+'_min': convert(v, 60) for k, v in values.items()}}


def _context(d: dict) -> dict:
    c = obj(field(d, 'run_context', 'summary'), 'run_context')
    text(field(c, 'run_id', 'run_context'), 'run_context.run_id')
    require(c.get('statistics_version') == '1.0', 'statistics_version')
    text(field(c, 'software_version', 'run_context'), 'software_version')
    p = c.get('policy')
    require(p in ('S1', 'S2', 'S3'), 'run_context.policy')
    scale = number(field(c, 'time_scale', 'run_context'), 'time_scale')
    require(math.isclose(scale, TIME_SCALE, rel_tol=1e-12, abs_tol=0), 'unsupported time_scale')
    t = number(field(c, 'epsilon_time_s', 'run_context'), 'epsilon_time_s', True)
    w = number(field(c, 'epsilon_workload_s', 'run_context'), 'epsilon_workload_s', True)
    enabled = field(c, 'time_constraint_enabled', 'run_context')
    require((w is not None and enabled is (t is not None)) if p == 'S3' else
            t is None and w is None and enabled is None, 'policy/tolerances mismatch')
    for k in ('configured_transport_count', 'configured_customer_count'):
        count(field(c, k, 'run_context'), k)
    for k in ('end_s', 'max_time_s'):
        number(field(c, k, 'run_context'), k, True)
    text(field(c, 'termination_reason', 'run_context'), 'termination_reason')
    return c


def _config_matches(c: dict, config: dict, transports: dict, customers: dict) -> None:
    # When Studio has the actual run snapshot, bind results to it, not just to one another.
    fleets = arr(config.get('fleets'), 'config.fleets')
    require(len(fleets) == 1, 'config.fleets')
    fleet = obj(fleets[0], 'config.fleets[0]')
    policy = {S1: 'S1', S2: 'S2', S3: 'S3'}.get(fleet.get('strategy') or config.get('fleetmanager_strategy'))
    require(policy == c['policy'], 'config/result policy mismatch')
    options = obj(fleet.get('optional') or {}, 'config.fleets.optional')
    for key in ('epsilon_time_s', 'epsilon_workload_s'):
        # Exact value, not rounded for display.
        require(options.get(key) == c[key], 'config/result tolerance mismatch')
    require(same(config.get('max_time'), c['max_time_s']), 'config/result max_time mismatch')
    host = text(config.get('host'), 'config.host')
    for group, rows in [('transports', transports), ('customers', customers)]:
        agents = arr(config.get(group), 'config.'+group)
        expected = {text(obj(a, 'config.agent').get('name'), 'config.agent.name') + '@' + host for a in agents}
        require(len(expected) == len(agents) and expected == set(rows), 'config/result agent identities mismatch: '+group)
        for a in agents:
            row = obj(rows[a['name']+'@'+host], 'configured agent result')
            require(a.get('position') == row.get('configured_position'), 'config/result position mismatch')
            require(same(a.get('delay'), row.get('configured_delay_s')), 'config/result delay mismatch')
            if group == 'transports':
                require(same(a.get('speed'), row.get('requested_speed_kmh')), 'config/result transport speed mismatch')
            else:
                require(a.get('destination') == row.get('configured_destination'), 'config/result destination mismatch')


def project(payloads: dict, config: dict | None = None) -> dict:
    s = payloads['summary']
    c = _context(s)
    for name, d in payloads.items():
        require(d.get('schema_version') == '1.0', name + ': unsupported schema_version')
        require(d.get('run_context') == c, name + ': run_context mismatch')
    require(s.get('units') == UNITS, 'summary.units')
    q = obj(s.get('quality'), 'summary.quality')
    quality = {k: boolean(field(q, k, 'quality'), 'quality.'+k) for k in
               ('statistics_consistent', 'data_complete', 'demand_complete')}
    issues = arr(field(q, 'issues', 'quality'), 'quality.issues')
    quality['issue_count'] = len(issues)
    # Publish only issue count to the educational API; original diagnostics stay in JSON.
    for key in ('counts', 'research_metrics'):
        obj(s.get(key), 'summary.'+key)
    fm = payloads['fleetmanager']
    for key in ('decisions', 'tradeoff_samples'):
        arr(fm.get(key), 'fleetmanager.'+key)
    obj(fm.get('decision_metrics'), 'fleetmanager.decision_metrics')
    arr(payloads['events'].get('events'), 'events.events')
    raw_t = obj(payloads['transports'].get('TaxiAgent'), 'TaxiAgent')
    raw_c = obj(payloads['customers'].get('TaxiCustomerAgent'), 'TaxiCustomerAgent')
    k = obj(s.get('kpis'), 'summary.kpis')
    nk = count(field(k, 'configured_customer_count', 'kpis'), 'K01.configured')
    done = count(field(k, 'completed_customer_count', 'kpis'), 'K01.completed')
    rate = number(field(k, 'completion_rate', 'kpis'), 'K01.rate', True)
    require(done <= nk and (rate is None or rate <= 1), 'K01.range')
    require(nk == c['configured_customer_count'], 'K01/context mismatch')
    # Never publish a certified result with an inconsistent population.
    require(len(raw_t) == c['configured_transport_count'] and len(raw_c) == nk, 'population mismatch')
    if config is not None:
        _config_matches(c, config, raw_t, raw_c)
    if quality['statistics_consistent']:
        require(same(rate, done/nk if nk else None), 'K01.rate mismatch')
        require(quality['demand_complete'] == bool(nk and done == nk), 'demand_complete mismatch')
    observed_divisor = 60 / c['time_scale']
    mapping = {
        'mean_estimated_pickup_time_s': ('mean_estimated_pickup_time_min', 60),
        'mean_waiting_time_observed_s': ('mean_waiting_time_equiv_min', observed_divisor),
        'mean_total_time_observed_s': ('mean_total_time_equiv_min', observed_divisor),
        'total_workload_s': ('total_workload_min', 60),
        'workload_range_s': ('workload_range_min', 60),
        'total_distance_m': ('total_distance_km', 1000),
        'empty_distance_m': ('empty_distance_km', 1000),
    }
    kpis = {'configured_customer_count': nk, 'completed_customer_count': done,
            'completion_rate_percent': None if rate is None else rate*100}
    for old, (new, divisor) in mapping.items():
        kpis[new] = convert(number(field(k, old, 'kpis'), old, True), divisor)
    coverage = {}
    raw_cov = obj(s.get('coverage'), 'coverage')
    for key, metric in [('K02', 'mean_estimated_pickup_time_s'), ('K03', 'mean_waiting_time_observed_s'),
                        ('K04', 'mean_total_time_observed_s')]:
        v = obj(raw_cov.get(key), 'coverage.'+key)
        n = count(v.get('valid_count'), key+'.valid_count')
        m = count(v.get('eligible_count'), key+'.eligible_count')
        require(n <= m <= nk and ((n == 0) == (k[metric] is None)), 'coverage.'+key+' mismatch')
        coverage[key] = {'valid_count': n, 'eligible_count': m}
    transports, transport_statistics, customers = [], [], []
    for tid, r in raw_t.items():
        r = obj(r, 'transport row')
        require(text(tid, 'transport id') == r.get('transport_id'), 'transport identity mismatch')
        row = {'transport_id': tid, 'completed_services': count(field(r, 'completed_services', 'transport'), 'completed_services', True)}
        for old, new, div in [('workload_s', 'workload_min', 60), ('total_distance_m', 'total_distance_km', 1000),
                              ('empty_distance_m', 'empty_distance_km', 1000)]:
            row[new] = convert(number(field(r, old, 'transport'), old, True), div)
        transports.append(row)
        a = stats(r.get('estimated_pickup_time'), 'estimated_pickup_time')
        b = stats(r.get('observed_workload'), 'observed_workload')
        require(a['count'] == b['count'], 'candidate population mismatch')
        transport_statistics.append({'transport_id': tid, 'estimated_pickup_time': a, 'observed_workload': b})
    for cid, r in raw_c.items():
        r = obj(r, 'customer row')
        require(text(cid, 'customer id') == r.get('customer_id'), 'customer identity mismatch')
        tid = text(field(r, 'transport_id', 'customer'), 'customer.transport_id', True)
        require(tid is None or tid in raw_t, 'customer transport identity mismatch')
        boolean(field(r, 'picked_up', 'customer'), 'customer.picked_up')
        status = r.get('status')
        require(status in ('not_started', 'waiting', 'assigned', 'in_delivery', 'completed', 'failed'), 'customer.status')
        row = {'customer_id': cid, 'transport_id': tid, 'status': status}
        for old, new, div in [('estimated_pickup_time_s', 'estimated_pickup_time_min', 60),
                              ('waiting_time_observed_s', 'waiting_time_equiv_min', observed_divisor),
                              ('total_time_observed_s', 'total_time_equiv_min', observed_divisor)]:
            row[new] = convert(number(field(r, old, 'customer'), old, True), div)
        customers.append(row)
    refs = obj(s.get('tolerance_references'), 'tolerance_references')
    require(refs.get('sampling_rule') == 'first_valid_multi_candidate_evaluation_per_customer', 'reference sampling rule')
    n = count(refs.get('strict_tradeoff_count'), 'strict_tradeoff_count')
    non = count(refs.get('non_tradeoff_count'), 'non_tradeoff_count')
    multi = count(refs.get('customers_with_multiple_candidates'), 'customers_with_multiple_candidates')
    require(n + non == multi <= nk, 'reference population mismatch')
    a = stats(refs.get('additional_time'), 'additional_time')
    b = stats(refs.get('workload_difference'), 'workload_difference')
    require(a['count'] == b['count'] == n, 'reference count mismatch')
    if n:
        require(a['min_min'] > 0 and b['min_min'] > 0, 'reference strict conflict mismatch')
    references = {'sampling_rule': refs['sampling_rule'], 'strict_tradeoff_count': n,
                  'non_tradeoff_count': non, 'customers_with_multiple_candidates': multi,
                  'additional_time': a, 'workload_difference': b}
    evolution = []
    last_count = 0
    last_time = 0
    raw_points = arr(s.get('workload_evolution'), 'workload_evolution')
    require(bool(raw_points), 'workload_evolution empty')
    for index, point in enumerate(raw_points):
        point = obj(point, 'G01 point')
        kind = point.get('kind')
        cc = count(point.get('completed_count'), 'G01.completed_count')
        ts = number(field(point, 'timestamp_s', 'G01'), 'G01.timestamp_s', True)
        require((index == 0 and kind == 'initial' and cc == 0 and ts == 0) or
                (index > 0 and kind == 'service' and cc == last_count+1 and ts is not None) or
                (index > 0 and index == len(raw_points)-1 and kind == 'final' and cc >= last_count), 'G01 order')
        require(cc <= done and (ts is None or ts >= last_time), 'G01 order/time')
        vals = obj(point.get('workload_by_transport_s'), 'G01.workload')
        require(set(vals) == set(raw_t), 'G01 transport identities')
        out = {tid: convert(number(v, 'G01 workload', True), 60) for tid, v in vals.items()}
        if index == 0:
            require(all(v == 0 for v in out.values()), 'G01 initial workload')
        elif quality['statistics_consistent']:
            previous = evolution[-1]['workload_by_transport_min']
            require(all(v is None or previous[tid] is None or v >= previous[tid] - 1e-7
                        for tid, v in out.items()), 'G01 decreasing workload')
        evolution.append({'kind': kind, 'completed_count': cc, 'label': 'End' if kind == 'final' else str(cc),
                          'timestamp_sim_min': convert(ts, observed_divisor), 'workload_by_transport_min': out})
        last_count = cc
        if ts is not None:
            last_time = ts
    if quality['statistics_consistent']:
        require(last_count == done, 'G01 completed count mismatch')
        require(sum(r['status'] == 'completed' for r in customers) == done, 'completed population mismatch')
        for r in transports:
            require(same(evolution[-1]['workload_by_transport_min'][r['transport_id']], r['workload_min']), 'G01 final workload mismatch')
        # Cross-check aggregates without replacing values calculated by the core.
        for key, column, pred in [('K02', 'estimated_pickup_time_s', lambda r: r['picked_up']),
                                  ('K03', 'waiting_time_observed_s', lambda r: r['picked_up']),
                                  ('K04', 'total_time_observed_s', lambda r: r['status'] == 'completed')]:
            population = [r for r in raw_c.values() if pred(r)]
            require(coverage[key]['eligible_count'] == len(population) and
                    coverage[key]['valid_count'] == sum(r[column] is not None for r in population),
                    'coverage/population mismatch: '+key)
        for aggregate, column in [('total_workload_s', 'workload_s'), ('total_distance_m', 'total_distance_m'),
                                  ('empty_distance_m', 'empty_distance_m')]:
            values = [r[column] for r in raw_t.values()]
            require(same(k[aggregate], None if any(v is None for v in values) else sum(values)),
                    'fleet aggregate mismatch: '+aggregate)
        values = [r['workload_s'] for r in raw_t.values()]
        require(same(k['workload_range_s'], max(values)-min(values) if values and all(v is not None for v in values) else None),
                'fleet workload range mismatch')
        if quality['data_complete']:
            require(all(k[f] is not None for f in ('total_workload_s', 'total_distance_m', 'empty_distance_m')),
                    'data_complete contradicts fleet totals')
    return {'schema_version': '1.0', 'presentation_version': '1.0',
            'context': {'core_run_id': c['run_id'], 'policy': c['policy'],
                        'time_scale': c['time_scale'], 'execution_seconds_per_sim_min': observed_divisor,
                        'epsilon_time_min': convert(c['epsilon_time_s'], 60),
                        'epsilon_workload_min': convert(c['epsilon_workload_s'], 60),
                        'epsilon_time_s': c['epsilon_time_s'], 'epsilon_workload_s': c['epsilon_workload_s'],
                        'time_constraint_enabled': c['time_constraint_enabled'],
                        'configured_transport_count': c['configured_transport_count'],
                        'configured_customer_count': nk, 'max_time_sim_min': convert(c['max_time_s'], observed_divisor),
                        'termination_reason': c['termination_reason']},
            'units': {'time': 'simulated_minutes', 'observed_time': 'equivalent_simulated_minutes', 'distance': 'kilometres', 'completion_rate': 'percent'},
            'kpis': kpis, 'coverage': coverage, 'quality': quality,
            'transports': transports, 'transport_statistics': transport_statistics, 'customers': customers,
            'tolerance_references': references, 'workload_evolution': evolution}


def load_results(run_dir: Path, process_status: str | None = None, *, require_config: bool = False) -> dict:
    """Return an explicit state and a presentation model, never a misleading empty KPI set."""
    result = {'state': 'unavailable', 'process_status': process_status, 'studio_run_id': run_dir.name,
              'missing_files': [], 'warnings': [], 'comparison_ready': False, 'model': None}
    if process_status in ACTIVE:
        result.update(state='pending', warnings=['Simulation is still running.'])
        return result
    missing = [name for name in FILES.values() if not (run_dir/name).is_file()]
    result['missing_files'] = missing
    if missing:
        result['warnings'].append('Educational result files are missing; no certified results are available.')
        return result
    try:
        # Summary is published last by the core; read it first after process termination.
        payloads = {key: read_json(run_dir/name) for key, name in FILES.items()}
        cp = run_dir/'config.json'
        config = read_json(cp) if require_config or cp.exists() else None
        model = project(payloads, config)
    except (ContractError, TypeError, KeyError, OverflowError) as exc:
        result.update(state='invalid', warnings=[str(exc) if isinstance(exc, ContractError) else 'Invalid contract structure.'])
        return result
    q = model['quality']
    result['quality'] = q
    if not q['statistics_consistent']:
        result.update(state='inconsistent', warnings=['Core reported inconsistent statistics. See original JSON diagnostics.'])
        return result
    result['model'] = model
    partial_coverage = any(v['valid_count'] != v['eligible_count'] for v in model['coverage'].values())
    if not q['data_complete']:
        result['warnings'].append('Statistical data are incomplete.')
    if not q['demand_complete']:
        result['warnings'].append('Not all configured customers were served.')
    if partial_coverage:
        result['warnings'].append('Some time KPIs have incomplete coverage.')
    if process_status not in (None, 'completed'):
        result['warnings'].append('Process did not finish normally.')
    result['state'] = 'incomplete' if result['warnings'] else 'valid'
    result['comparison_ready'] = result['state'] == 'valid' and process_status == 'completed'
    return result
