import unittest
from audit_011d02b_failure import direct_routes, map_context


class FailureAuditTests(unittest.TestCase):
    def test_direct_and_tail_call_routes(self):
        raw = '''03a00100 <_Znwj>:
 3a00100: eb000001 bl 3a00108 <malloc>
 3a00104: eaffffff b 3a00100 <_Znwj+0x0>
03a00108 <malloc>:
 3a00108: eaffffff b 3a00120 <rt_malloc>
03a00110 <__emutls_get_address>:
 3a00110: f000 f800 bl 3a00108 <malloc>
 3a00114: 4780 blx r0
03a00120 <rt_malloc>:
 3a00120: eb000001 bl 3a00140 <rt_smem_alloc>
03a00130 <other>:
 3a00130: eb000001 bl 3a00108 <malloc>
 3a00134: eb000001 bl 3a00180 <irrelevant>
'''
        self.assertEqual(direct_routes(raw), {'_Znwj':['malloc'], 'malloc':['rt_malloc'],
                         '__emutls_get_address':['malloc'], 'rt_malloc':['rt_smem_alloc'],
                         'other':['malloc']})

    def test_veneer_kept(self):
        self.assertEqual(direct_routes('0010 <_Znwj>:\n 10: f000 f800 bl 20 <__malloc_from_arm>\n'),
                         {'_Znwj':['__malloc_from_arm']})

    def test_map_context(self):
        raw = 'unrelated\nmore\nlibc.a(mallocr.o)\n .text._malloc_r\n 0x001 _malloc_r\nnext\nend\n'
        self.assertIn('libc.a(mallocr.o)',map_context(raw))
        self.assertNotIn('unrelated',map_context(raw))


if __name__ == '__main__':
    unittest.main()
