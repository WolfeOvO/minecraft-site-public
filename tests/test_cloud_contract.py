import unittest
from pathlib import Path
import ast
import importlib.util

ROOT=Path(__file__).resolve().parents[1]

class CloudContract(unittest.TestCase):
 def test_actions_cannot_schedule_the_production_chain(self):
  import yaml
  workflow=yaml.load((ROOT/'.github/workflows/full-cloud-chain.yml').read_text(),Loader=yaml.BaseLoader)
  self.assertEqual(workflow['on'].get('schedule',[]), [])
  self.assertIn('workflow_dispatch', workflow['on'])
  environment=workflow['jobs']['build']['env']
  self.assertIn('github.event.schedule',environment['REFRESH_MODE'])
  publication=next(step for step in workflow['jobs']['build']['steps']
                   if step.get('name')=='Publish hash-sealed GitHub branch for Cloudflare native build')
  self.assertIn("github.event_name == 'schedule'",publication['if'])

 def test_every_shipped_python_file_compiles(self):
  for folder in ('minecraft','cloud','collectors/scripts','scripts'):
   for path in (ROOT/folder).rglob('*.py'):
    with self.subTest(path=path.relative_to(ROOT).as_posix()):
     compile(path.read_bytes(),str(path),'exec')

 def test_verifier_rejects_unresolved_static_target(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('cloud_verify',ROOT/'cloud/verify.py')
  self.assertTrue((ROOT/'cloud/verify.py').exists(), 'cloud verifier missing')
  module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  self.assertEqual(module.local_file('/missing/'),'missing/index.html')
  self.assertEqual(module.local_file('/.'),'index.html')

 def test_search_identity_survives_mc_projection(self):
  from minecraft.projection.projector import Projector
  spec=importlib.util.spec_from_file_location('cloud_build',ROOT/'cloud/build.py')
  self.assertTrue(spec and spec.loader and (ROOT/'cloud/build.py').exists(), 'cloud build entry missing')
  module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  env=Projector(['minecraft/index.html','download/android/1-0/a/index.html'])
  rows=module.project_search([{'title':'a','location':'download/android/1-0/a/','identity_id':'opaque','aliases':['raw'], 'canonical_location':'download/android/1-0/a/'}],env)
  self.assertEqual(rows[0]['identity_id'],'opaque')
  self.assertEqual(rows[0]['aliases'],['raw'])
  self.assertEqual(rows[0]['canonical_location'],'download/android/1-0/a/')
  self.assertEqual(module.project_search([{'title':'home','location':'minecraft/'}],env)[0]['location'],'')

 def test_renderer_inputs_are_portable(self):
  violations=[]
  for name in ['cards','logos','version_images','wiki_binding','wikicontent','launchers']:
   for node in ast.walk(ast.parse((ROOT/'minecraft'/f'{name}.py').read_text())):
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='Path' and node.args and isinstance(node.args[0],ast.Constant) and str(node.args[0].value).startswith('/data/minecraft-sources/data/'):
     violations.append(name+':'+str(node.lineno))
  self.assertEqual(violations,[], 'cloud renderer must use configured MINECRAFT_DATA')

if __name__=='__main__':unittest.main()
