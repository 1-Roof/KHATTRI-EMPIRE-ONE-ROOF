import json,re,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];PAGE=ROOT/'dashboard/rough-timing-player.html'
class Ep01RoughTimingPlayerTests(unittest.TestCase):
 def test_builder_uses_exact_plan_without_final_claim(self):
  r=subprocess.run(['python3',str(ROOT/'scripts/build_ep01_rough_timing_player.py')],cwd=ROOT,capture_output=True,text=True)
  self.assertEqual(r.returncode,0,r.stdout+r.stderr);x=json.loads(r.stdout);self.assertEqual((x['runtime_seconds'],x['shots']),(510,42));self.assertFalse(x['rendered_animatic'])
  # Concept stills are private-archive material (gc-private-20261225): in a
  # skeleton clone the shots honestly fall back to placeholders (0 backed).
  _concepts=ROOT/'toonbaazi/production/episodes/tb-s01e01/generated-concepts'
  if any((_concepts/n).is_file() for n in ('BG_CAFE_WIDE_DNA_V2.jpg','CHAR_TRIO_CAFE_DNA_V2.jpg','PROP_PUBLIC_BOARD_DNA_V2.jpg')):
   self.assertGreater(x['concept_backed_shots'],0)
  else:
   self.assertEqual(x['concept_backed_shots'],0)
 def test_page_is_playable_and_fail_closed(self):
  page=PAGE.read_text();m=re.search(r'<script type="application/json" id="data">(.*?)</script>',page);self.assertIsNotNone(m);x=json.loads(m.group(1))
  self.assertEqual(x['status'],'ROUGH_TIMING_PLAYER_NOT_RENDERED_ANIMATIC');self.assertEqual(x['shot_count'],42);self.assertTrue(all(v is False for v in x['boundaries'].values()))
  for marker in ('1× real time','4× review','10× scan','Concept images are unapproved','PLACEHOLDER'):self.assertIn(marker,page)
  self.assertIn('/rough-timing-player.html',(ROOT/'dashboard/index.html').read_text())
if __name__=='__main__':unittest.main()
