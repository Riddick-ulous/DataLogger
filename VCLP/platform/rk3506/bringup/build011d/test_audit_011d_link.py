import subprocess
import tempfile
import unittest
from pathlib import Path

from audit_011d_link import archive_link, defined_symbols, unresolved


class LinkAuditTests(unittest.TestCase):
    def test_global_symbol_parser(self):
        self.assertEqual(defined_symbols('0000 T global\n0004 t local\n U missing\n0008 W weak\n000c B data'),
                         {'global','weak','data'})

    def test_real_relocatable_archive_resolution(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            (d/'app.c').write_text('extern int provide(void); int app(void){return provide();}')
            (d/'provider.c').write_text('extern int platform(void); int provide(void){return platform();}')
            for name in ('app','provider'):
                subprocess.run(['gcc','-c',str(d/(name+'.c')),'-o',str(d/(name+'.o'))],check=True)
            archive = d/'libprovider.a'
            subprocess.run(['ar','rcs',str(archive),str(d/'provider.o')],check=True)
            log=d/'audit.log'
            self.assertEqual(unresolved('nm',d/'app.o',log),['provide'])
            linked=archive_link('gcc',['-no-pie'],d/'app.o',[archive],d,log)
            self.assertEqual(unresolved('nm',linked,log),['platform'])
            self.assertTrue((d/'sdk-link.map').is_file())


if __name__ == '__main__':
    unittest.main()
