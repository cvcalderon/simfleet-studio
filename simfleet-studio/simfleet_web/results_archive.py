"""ST06: one read-only export of a terminal educational run."""
from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from .educational_results import FILES, TERMINAL, ContractError, read_json, load_results
from .results import _render_workbook


class ArchiveUnavailable(ValueError):
    pass


_STATUS_FIELDS = ('id', 'project_id', 'project_name', 'scenario_name', 'status',
                  'created_at', 'started_at', 'finished_at', 'return_code')


def _secret_key(key: str) -> bool:
    k = re.sub(r'[^a-z0-9]', '', key.lower())
    return any(word in k for word in ('password', 'passwd', 'passphrase', 'secret',
               'token', 'apikey', 'accesskey', 'privatekey', 'credential', 'authorization')) or k in {'pwd', 'auth', 'cookie', 'cookies'}


def _strings(value):
    if isinstance(value, str) and value:
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _clean_config(value, secrets: set[str]):
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if _secret_key(key):
                secrets.update(_strings(item))
            else:
                cleaned[key] = _clean_config(item, secrets)
        return cleaned
    if isinstance(value, list):
        return [_clean_config(item, secrets) for item in value]
    if isinstance(value, str) and '://' in value:
        url = urlsplit(value)
        if url.scheme and url.netloc:
            # Preserve the routing endpoint but remove URL userinfo and sensitive query parameters.
            query = parse_qsl(url.query, keep_blank_values=True)
            sensitive = [(k, v) for k, v in query if _secret_key(k)]
            if url.username is not None or sensitive:
                secrets.update(unquote(v) for v in (url.username, url.password) if v)
                secrets.update(v for _, v in sensitive if v)
                return urlunsplit((url.scheme, url.netloc.rsplit('@', 1)[-1], url.path,
                                   urlencode([(k,v) for k,v in query if not _secret_key(k)]), ''))
    return value


def _unsafe(value, secrets: set[str]) -> bool:
    """Fail closed on recognized credential keys/values or authenticated URLs.

    Not a general-purpose DLP/anonymization system; unknown free-text secrets
    cannot be guaranteed detectable. Never rewrite original statistical files.
    """
    if isinstance(value, dict):
        return any((_secret_key(k) and v not in (None, '', [], {})) or
                   _unsafe(k, secrets) or _unsafe(v, secrets) for k,v in value.items())
    if isinstance(value, list):
        return any(_unsafe(v, secrets) for v in value)
    if isinstance(value, str):
        if any(value == s or (len(s) >= 8 and s in value) for s in secrets):
            return True
        if '://' in value:
            url = urlsplit(value)
            if url.netloc and (url.username is not None or any(_secret_key(k) for k,_ in parse_qsl(url.query))):
                return True
    return False


def _json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode('utf-8')


def archive_filename(run_id: str) -> str:
    safe = re.sub(r'[^A-Za-z0-9_-]', '_', run_id)[:100]
    return f'simfleet_results_{safe or "simulation"}.zip'


def _readme(outcome: dict) -> bytes:
    m = outcome['model']; c = m['context']
    return f'''SimFleet Studio - Resultados de una ejecución
Contrato estadístico JSON 1.0 | Exportación ST06-R1

IDENTIFICACIÓN
Studio run ID: {outcome['studio_run_id']}
Core run ID: {c['core_run_id']}
Política: {c['policy']}
Estado del proceso: {outcome['process_status']}
Estado estadístico: {outcome['state']}
Preparado para comparación directa: {'Sí' if outcome['comparison_ready'] else 'No'}

ESCALA TEMPORAL
1 minuto simulado = 4,3 segundos reales de ejecución.
Factor K = 60 / 4,3 = 13,953488372093023.
El Excel y Results muestran minutos simulados y kilómetros.
Los cinco JSON estadísticos conservan las unidades originales del core:
- ETA, carga acumulada, diferencias y tolerancias epsilon: segundos nominales
  (ya escalados). Para obtener minutos simulados, dividir entre 60.
- Espera observada, tiempo total observado y timestamps de ejecución:
  segundos reales. Para obtener minutos simulados equivalentes, dividir entre 4,3.
  Incluyen latencias y efectos de la ejecución asíncrona.
- osrm_duration_s: segundos estimados por el motor de rutas; no es una
  duración nominal de carga ni un tiempo observado de ejecución.
- Distancias: metros; dividir entre 1.000 para obtener kilómetros.
- Tasa de finalización: proporción; multiplicar por 100 para obtener porcentaje.
- config.json: speed en km/h acelerados (dividir por K para km/h nominales);
  max_time y delay en segundos reales (dividir por 4,3 para minutos simulados).
  epsilon_time_s y epsilon_workload_s en segundos nominales (dividir por 60).
No aplicar el factor K dos veces. Consultar units y run_context en los JSON.

ARCHIVOS
En la raíz del ZIP se encuentra results.xlsx, destinado al estudiante.
La carpeta research_data/ contiene el resto de archivos, incluido este README.
Para la investigación, conservar el ZIP completo.

results.xlsx: cuatro hojas educativas (Summary, Transports, Transport Statistics,
Customers). Datos de la misma ejecución; no contiene comparaciones automáticas.
simfleet_metrics_summary.json: KPI globales, cobertura, calidad, referencias epsilon y G01.
simfleet_metrics_taxi.json: resultados finales y estadísticos de candidatura (G02).
simfleet_metrics_taxicustomer.json: resultados individuales y tiempos del Customer.
simfleet_metrics_fleetmanager.json: decisiones, candidatos, filtros y muestras contrastivas.
simfleet_events.json: eventos primarios. Los cinco JSON se copian byte a byte.
config.json: copia de la configuración ejecutada, sin campos de credenciales
reconocidos; se retira también autenticación reconocida en URL. Para reejecutar,
configurar las credenciales localmente. No sustituye a la configuración privada.
status.json: selección de metadatos del proceso, sin errores de texto libre;
contiene también el estado estadístico y la disponibilidad comparativa.
SHA256SUMS.txt: SHA-256 de cada archivo del ZIP excepto el propio manifiesto.
Las rutas del manifiesto son relativas a la raíz del ZIP; verificar desde allí
(por ejemplo, sha256sum -c research_data/SHA256SUMS.txt).
process.log y otros archivos locales no se exportan por seguridad y privacidad.
El paquete no anonimiza coordenadas, nombres ni identificadores de agentes.
Revisar antes de distribuir fuera del entorno docente/investigador.

INTERPRETACIÓN
La carga y las distancias suman tramos completados. Una asignación aceptada
no equivale a un servicio completado. K02/K03/K04 incluyen cobertura de muestra.
G01: carga acumulada por servicio completado; End no es un servicio adicional.
G02: estadísticas marginales de candidatos válidos antes de filtros, no una
única decisión ni una frontera epsilon. Las referencias epsilon proceden de la
primera evaluación multicandidato válida por Customer, con conflicto estricto;
son orientativas y distintas de las tolerancias usadas como entrada.
null / celda vacía: no disponible o no aplicable. Cero: valor numérico válido.
En S3, epsilon temporal null desactiva el filtro; 0 es tolerancia estricta.
N = 0 en referencias significa que no hay observaciones contrastivas válidas.
Un proceso terminado no garantiza demanda completa ni datos consistentes.
Consultar quality, coverage y las advertencias de Summary antes de comparar.
'''.encode('utf-8')


def build_results_archive(run_dir: Path) -> bytes:
    """Validate a private snapshot, then publish only explicitly listed members."""
    run_dir = Path(run_dir)
    try:
        if run_dir.is_symlink() or (run_dir/'status.json').is_symlink():
            raise ArchiveUnavailable('Run directory is not eligible for export.')
        status = read_json(run_dir/'status.json')
        if status.get('status') not in TERMINAL:
            raise ArchiveUnavailable('The simulation has no terminal process status.')
        names = [*FILES.values(), 'config.json', 'status.json']
        # Snapshot each file once, then validate and render exactly that snapshot.
        with tempfile.TemporaryDirectory(prefix='simfleet-export-') as tmp:
            snapshot = Path(tmp)/run_dir.name
            snapshot.mkdir()
            original = {}
            for name in names:
                path = run_dir/name
                if path.is_symlink() or not path.is_file():
                    raise ArchiveUnavailable('Required results are missing or not eligible for export.')
                original[name] = path.read_bytes()
                (snapshot/name).write_bytes(original[name])
            status = read_json(snapshot/'status.json')
            if status.get('status') not in TERMINAL or status.get('id') != run_dir.name:
                raise ArchiveUnavailable('Run status or identity is not eligible for export.')
            outcome = load_results(snapshot, status['status'], require_config=True)
            if outcome['state'] not in ('valid', 'incomplete') or outcome['model'] is None:
                raise ArchiveUnavailable('Educational results are not available for export: '+outcome['state'])
            secrets: set[str] = set()
            config = _clean_config(read_json(snapshot/'config.json'), secrets)
            safe_status = {k:status[k] for k in _STATUS_FIELDS if k in status}
            safe_status.update(statistics_status=outcome['state'], comparison_ready=outcome['comparison_ready'],
                               core_run_id=outcome['model']['context']['core_run_id'])
            # Raw files remain untouched. If recognized credentials occur in them, block export.
            if any(_unsafe(read_json(snapshot/name), secrets) for name in FILES.values()) or _unsafe(config, secrets) or _unsafe(safe_status, secrets):
                raise ArchiveUnavailable('Potential credentials in exported data; archive not created.')
            members = {'results.xlsx':_render_workbook(outcome, safe_status),
                       'research_data/README.txt':_readme(outcome),
                       'research_data/config.json':_json_bytes(config),
                       'research_data/status.json':_json_bytes(safe_status)}
            members.update({f'research_data/{name}':original[name] for name in FILES.values()})
            members['research_data/SHA256SUMS.txt'] = ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(members.items())).encode('ascii')
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name, data in members.items():
                    archive.writestr(name, data)
            return buffer.getvalue()
    except (OSError, ContractError, ValueError, RecursionError) as exc:
        if isinstance(exc, ArchiveUnavailable):
            raise
        raise ArchiveUnavailable('Could not prepare a valid results archive.') from exc
