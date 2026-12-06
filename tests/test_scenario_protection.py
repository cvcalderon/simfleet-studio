import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

from simfleet_web.api import ProjectPayload, create_app
from simfleet_web.configuration import predefined_config


class ScenarioProtectionTests(unittest.TestCase):
    def test_legacy_predefined_is_migrated_without_changing_other_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp))
            storage = app.state.storage
            old = predefined_config()
            old['fleetmanager_strategy'] = 'simfleet.common.lib.fleet.strategies.logisticfleetmanager.FewerCustomersRequestBehaviour'
            old['transports'][0]['speed'] = 830
            preset = storage.load_predefined_project('Predefined', old)
            other = storage.create_project('User scenario', old)
            run = storage.create_run(preset['id'], old)
            original_run = storage.get_run(run['id'])
            bootstrap = next(r.endpoint for r in app.routes if getattr(r, 'path', None) == '/api/bootstrap')
            bootstrap()
            updated = storage.get_project(preset['id'])
            self.assertEqual(predefined_config(), updated['config'])
            self.assertEqual(old, storage.get_project(other['id'])['config'])
            self.assertEqual(original_run, storage.get_run(run['id']))
            self.assertEqual(old, storage._read_json(storage.run_dir(run['id']) / 'config.json'))
            backups = list((storage.projects_dir / preset['id']).glob('scenario.pre-st08-*.json'))
            self.assertEqual(1, len(backups))
            self.assertEqual(old, storage._read_json(backups[0]))
            bootstrap()
            self.assertEqual(backups, list((storage.projects_dir / preset['id']).glob('scenario.pre-st08-*.json')))

    def test_predefined_is_available_and_protected_but_copies_are_editable(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp))
            def endpoint(path, method):
                return next(r.endpoint for r in app.routes
                            if getattr(r, 'path', None) == path and method in r.methods)
            bootstrap = endpoint('/api/bootstrap', 'GET')()
            presets = [p for p in bootstrap['projects'] if p.get('kind') == 'predefined']
            self.assertEqual(1, len(presets))
            preset_id = presets[0]['id']
            get = endpoint('/api/projects/{project_id}', 'GET')
            update = endpoint('/api/projects/{project_id}', 'PUT')
            delete = endpoint('/api/projects/{project_id}', 'DELETE')
            create = endpoint('/api/projects', 'POST')
            original = get(preset_id)
            payload = ProjectPayload(name='Changed', config=bootstrap['default_config'])
            for call in (lambda: update(preset_id, payload), lambda: delete(preset_id)):
                with self.assertRaises(HTTPException) as error:
                    call()
                self.assertEqual(403, error.exception.status_code)
            self.assertEqual(original, endpoint('/api/projects/predefined', 'POST')())
            self.assertEqual(original, get(preset_id))
            with self.assertRaises(HTTPException) as error:
                create(ProjectPayload(name='  ', config={}))
            self.assertEqual(422, error.exception.status_code)

            for name, config in [('Blank', bootstrap['default_config']), ('Copy', bootstrap['predefined_config'])]:
                project = create(ProjectPayload(name=name, config=config))
                self.assertNotEqual(preset_id, project['id'])
                self.assertNotEqual('predefined', project.get('kind'))
                self.assertEqual(config, project['config'])
                updated = update(project['id'], ProjectPayload(name=name + ' edited', config=config))
                self.assertEqual(name + ' edited', updated['name'])
                delete(project['id'])


if __name__ == '__main__':
    unittest.main()
