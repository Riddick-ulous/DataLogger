import unittest
from audit_011d02b_failure import direct_routes
from rtos_allocator import audit, REQUIRED_EDGES


def fixture():
    # The reported ARM/Thumb malloc routes, with the additional required
    # delete-to-free edge and heap init symbol included in this host fixture.
    names = sorted(set(REQUIRED_EDGES) | set(REQUIRED_EDGES.values()) | {
        'vclp_011d_link_probe','vclp_011d_static_selfcheck','vclp_get_app_v1',
        'vclp_get_api_v1','__emutls_get_address','rt_system_heap_init'})
    rows = '\n'.join(f'{0x03a00000+16*i:08x} 00000010 T {n}' for i,n in enumerate(names))
    rows += '\n03a31a60 B __heap_begin\n03b00000 B __heap_end\n03a28000 R __exidx_start\n03a29000 R __exidx_end\n'
    routes = {caller:[target] for caller,target in REQUIRED_EDGES.items()}
    for name in ('malloc','free','realloc'):
        routes[name] = ['__'+REQUIRED_EDGES[name]+'_from_thumb']
    return rows,routes


class AllocatorTests(unittest.TestCase):
    def test_pinned_route(self):
        symbols,routes = fixture()
        report = audit(symbols,'',routes)
        self.assertEqual(report['rtos_heap_bytes'],0xce5a0)
        self.assertFalse(report['app_heap_isolation_enforced'])
        self.assertFalse(report['runtime_heap_usage_measured'])
        self.assertEqual(report['allocator_static_edges']['malloc'],['___malloc_r_from_thumb'])

    def test_missing_and_diverted_route(self):
        symbols,routes = fixture()
        for caller in REQUIRED_EDGES:
            with self.subTest(caller=caller):
                broken = routes | {caller: ['different_allocator']}
                with self.assertRaisesRegex(ValueError,'call path missing'):
                    audit(symbols,'',broken)
        with self.assertRaisesRegex(ValueError,'Unexpected break allocator'):
            audit(symbols,'',routes|{'malloc':['___malloc_r_from_thumb','_sbrk_r']})

    def test_heap_and_unwind_bounds(self):
        symbols,routes = fixture()
        for original,replacement in [('03a31a60','03ac0000'),('03b00000','03b10000'),
                                     ('03a31a60','03a31a61'),('03a29000','03a29001'),
                                     ('03a29000','03a40000')]:
            with self.subTest(replacement=replacement):
                with self.assertRaises(ValueError):
                    audit(symbols.replace(original,replacement),'',routes)

    def test_missing_symbol_and_legacy_arena(self):
        symbols,routes = fixture()
        with self.assertRaisesRegex(ValueError,'symbols missing'):
            audit(symbols.replace('rt_system_heap_init','unrelated'),'',routes)
        with self.assertRaisesRegex(ValueError,'Obsolete allocator'):
            audit(symbols+'03a30000 00010000 b vclp_cpp_heap\n','',routes)

    def test_unresolved(self):
        symbols,routes = fixture()
        self.assertEqual(audit(symbols,' w _ITM_RU1\n',routes)['undefined_weak'],['_ITM_RU1'])
        with self.assertRaisesRegex(ValueError,'Strong unresolved'):
            audit(symbols,' U malloc\n',routes)

    def test_actual_disassembly_parser_delete_veneer(self):
        text = '03a00000 <_ZdlPv>:\n 3a00000: f000 b800 b.w 3a00010 <__free_from_arm>\n'
        self.assertEqual(direct_routes(text),{'_ZdlPv':['__free_from_arm']})


if __name__ == '__main__':
    unittest.main()
