import importlib.util
from pathlib import Path
import tempfile
from unittest import TestCase, mock

spec = importlib.util.spec_from_file_location('manager', Path(__file__).resolve().parents[1]/'containers/manager.py')
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


class CatalogTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        patch = mock.patch.multiple(manager, HOME=home, UNITS=home/'units', IMAGE=home/'image')
        patch.start()
        self.addCleanup(patch.stop)

    @mock.patch.object(manager, 'run')
    def test_invalid_requests_have_no_side_effects(self, run):
        for payload in [[], None, {}, {'action':'exec'}, {'action':'install','image':'other'},
                        {'action':'start','app':'other'}, {'action':'restart','app':[]},
                        {'action':'stop','app':'../heartbeat'}, {'action':'create','app':'load','args':[]},
                        {'action':'logs','app':'heartbeat','file':'anything'}]:
            with self.assertRaises(ValueError):
                manager.dispatch(payload)
        run.assert_not_called()

    @mock.patch.object(manager, 'unit')
    def test_static_definition_and_boot_target(self, unit):
        for enabled in (True,False):
            manager.configure('load','a'*64,enabled)
            content = manager.definition('load').read_text()
            for field in ('Pull=never','Network=none','ReadOnly=true','User=65534:65534',
                          'DropCapability=all','MemoryMax=128M','TasksMax=64','NoNewPrivileges=true'):
                self.assertIn(field,content)
            self.assertEqual('WantedBy=a2core-catalog.target' in content,enabled)
            unit.assert_called_with('daemon-reload')

    @mock.patch.object(manager, 'run')
    def test_in_use_image_and_running_app_protected(self, run):
        manager.UNITS.mkdir()
        manager.definition('heartbeat').touch()
        with self.assertRaises(manager.Conflict):
            manager.dispatch({'action':'uninstall'})
        run.assert_not_called()
        run.return_value='ActiveState=active'
        with self.assertRaises(manager.Conflict):
            manager.dispatch({'action':'remove','app':'heartbeat'})
        self.assertTrue(manager.definition('heartbeat').exists())

    def test_logs_are_bounded(self):
        self.assertEqual(manager.logs('load'),'')
        manager.logfile('load').write_text('stamp stdout F ignored\n'+'stamp stdout F ok\n'*800)
        self.assertEqual(manager.logs('load').splitlines(),['ok']*50)

    @mock.patch.object(manager, 'unit')
    def test_usage(self,unit):
        manager.UNITS.mkdir()
        manager.definition('load').touch()
        unit.side_effect=['ActiveState=active\nMemoryCurrent=123\nCPUUsageNSec='+str(i)
                          for i in (0,120000000)]
        manager.samples.clear()
        with mock.patch.object(manager.time,'monotonic_ns',side_effect=[1,1000000001]):
            self.assertNotIn('cpu',manager.status('load'))
            result=manager.status('load')
        self.assertEqual(result['cpu'],12)
        self.assertEqual(result['memory'],123)
