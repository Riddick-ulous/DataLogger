import unittest
from ibn_011c05 import observe, VECTORS, FIT

BOOT = {'transaction':'1'*32,'boot_epoch':7}
DIAG = {'latest':0,'live_mask':3,'invalid':0,'errors':[0,0],'sticky_irq':[0,0]}

def frame(i,bus=0):
    ident,ide,fd,brs,dlc,data=VECTORS[i]
    return dict(bus=bus, identifier=ident, ide=ide, fd=fd, brs=brs, dlc=dlc,
                length=len(data), payload=data.hex(), direction='RX',rtr=False,
                timestamp_quality='LOCAL_FIFO_SERVICE_APPROX',source_ns=i)

class Link:
    def __init__(self, rows, **overrides): self.rows=rows; self.overrides=overrides
    def can_read(self,cursor,limit,boot,expected_fit):
        assert expected_fit==FIT and boot==BOOT
        rows,self.rows=self.rows,[]
        return dict(boot=BOOT, cursor=cursor+len(rows),frames=rows,
                    overwritten_before_filter=0,diagnostics=DIAG)|self.overrides
    def probe(self): return dict(boot=BOOT,status=dict(source=1,fit_sha256=FIT),heartbeats_progressing=True)

class Tests(unittest.TestCase):
    def run_observe(self,link,bus=0):
        ticks=iter(range(100))
        return observe(link,dict(boot=BOOT,diagnostics=DIAG),bus,5,lambda _:None,
                       clock=lambda:next(ticks),sleep=lambda _:None)
    def test_both_buses(self):
        for bus in (0,1):
            self.assertEqual(self.run_observe(Link([frame(i,bus) for i in range(4)]),bus)['state'],'CAN_VECTORS_VERIFIED')
    def test_timeout(self):
        self.assertEqual(self.run_observe(Link([frame(0)]))['missing_indices'],[1,2,3])
    def test_wrong_payload(self):
        rows=[frame(i) for i in range(4)];rows[3]['payload']='00'*64
        self.assertEqual(self.run_observe(Link(rows))['missing_indices'],[3])
    def test_wrong_bus(self):
        with self.assertRaises(ValueError): self.run_observe(Link([frame(0,1)]))
    def test_overwrite(self):
        with self.assertRaises(ValueError): self.run_observe(Link([],overwritten_before_filter=1))
    def test_fault(self):
        with self.assertRaises(ValueError): self.run_observe(Link([],diagnostics=DIAG|{'errors':[1,0]}))
    def test_boot(self):
        with self.assertRaises(ValueError): self.run_observe(Link([],boot={'transaction':'2'*32,'boot_epoch':8}))
    def test_timestamp_regression(self):
        with self.assertRaises(ValueError): self.run_observe(Link([frame(1),frame(0)]))
