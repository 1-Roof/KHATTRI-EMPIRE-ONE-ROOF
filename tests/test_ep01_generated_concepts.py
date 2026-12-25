import hashlib,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
RECEIPT=ROOT/'toonbaazi/production/episodes/tb-s01e01/generated-concepts/concept-receipt.json'
MANIFEST=ROOT/'toonbaazi/output/tb-s01e01/evidence/generated-concepts-private-manifest-20261225.json'
class Ep01GeneratedConceptTests(unittest.TestCase):
 def test_all_concepts_are_hash_pinned_and_not_misrepresented(self):
  x=json.loads(RECEIPT.read_text(encoding='utf-8'))
  self.assertEqual(x['parent_project'],'ULTIMATE EXTREME GOD-TIER');self.assertEqual(x['subproject'],'CH2')
  self.assertEqual(len(x['concepts']),6);self.assertEqual(x['review_summary']['concepts_approved'],0)
  self.assertEqual(x['review_summary']['production_ready_assets'],0);self.assertEqual(x['review_summary']['rights_cleared_assets'],0)
  self.assertTrue(all(v is False for v in x['boundaries'].values()))
  # Public repo is skeleton-only: the 51 media files live in a verified
  # Drive+Dropbox private archive. The committed evidence manifest pins every
  # file; receipt pins must match it exactly, and any locally restored copy
  # must hash-match too.
  m=json.loads(MANIFEST.read_text(encoding='utf-8'))
  pinned={r['path']:r for r in m['files']}
  self.assertEqual(len(pinned),51)
  for row in x['concepts']:
   self.assertIn(row['path'],pinned,row['path'])
   self.assertEqual(pinned[row['path']]['sha256'],row['sha256'])
   p=ROOT/row['path']
   if p.is_file():
    self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),row['sha256'])
 def test_private_shift_archive_anchors_are_recorded(self):
  m=json.loads(MANIFEST.read_text(encoding='utf-8'))
  arch=m['archive']
  self.assertEqual(arch['name'],'gc-private-20261225.tar.gz')
  self.assertEqual(len(arch['files'] if 'files' in arch else arch['parts']),2)
  for part in arch['parts']:
   self.assertEqual(part['drive']['md5'],part['md5'])
   self.assertTrue(part['drive']['id']);self.assertTrue(part['dropbox']['rev'])
   self.assertEqual(part['dropbox']['bytes'],part['bytes'])
 def test_dna_v2_remains_direction_not_final_art(self):
  x=json.loads(RECEIPT.read_text(encoding='utf-8'));v2=[r for r in x['concepts'] if r['brief_id'].endswith('DNA_V2')]
  self.assertEqual(len(v2),3);self.assertTrue(all(len(r['review'])>=80 for r in v2))
  self.assertEqual(x['review_summary']['v3_option_pairs_rejected_by_owner'],1)
if __name__=='__main__':unittest.main()
