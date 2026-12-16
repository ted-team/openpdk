"""Single-finger inverter fixture. All geometry in microns."""
from pathlib import Path
import re
import subprocess


def require(ok, message):
    if not ok:
        raise ValueError(message)


def simulate(stage, netlist):
    Path(stage+'.cir').write_text(f"""Mini inverter
.include model.inc
{netlist}
Vs vdd 0 1.2
Vin in 0 pulse(0 1.2 1n 20p 20p 2n 5n)
Cl out 0 5f
.tran 1p 5n
.measure tran high find v(out) at=0.9n
.measure tran low find v(out) at=2.9n
.measure tran delay trig v(in) val=0.6 rise=1 targ v(out) val=0.6 fall=1
.end
""")
    subprocess.run(['ngspice','-b','-o',stage+'.log',stage+'.cir'], check=True,
                   stdout=subprocess.DEVNULL)
    log = Path(stage+'.log').read_text()
    high, low, delay = [float(re.search(r'^'+key+r'\s*=\s*(\S+)', log, re.M)[1])
                        for key in ('high','low','delay')]
    require(high > 1.08 and low < 0.12 and 0 < delay < 1e-9, stage)
    print(stage, 'high/low (V)', high, low, 'fall delay (ps)', delay*1e12)
    return delay


def covers(a,b):
    return a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]


def hit(a,b):
    return all(max(a[i],b[i]) < min(a[i+2],b[i+2]) for i in (0,1))


def only(items):
    item, = items
    return item


# Fixture ports are physical probe points on four straight M1 tracks.
ports = {'0':(-0.8,0.5),'in':(-0.8,2),'out':(1.7,2),'vdd':(-0.8,3.5)}


def extract(layers):
    od, po, ct, metal, nw = layers
    require(list(map(len,layers)) == [2,3,5,4,1], 'shape count')
    for layer, limit in zip(layers, [0.5,0.18,0.19,0.3,0.5]):
        for x,y,u,v in layer:
            require(min(u-x,v-y) >= limit-1e-8, 'DRC width')
    for i,a in enumerate(metal):
        for b in metal[:i]:
            gap = max(max(a[k],b[k])-min(a[k+2],b[k+2]) for k in (0,1))
            require(gap >= 0.15, 'DRC spacing')
    wires = {net:only(m for m in metal if covers(m,point*2))
             for net,point in ports.items()}
    require(len(set(wires.values()))==4,'M1 port short')

    def net(contact):
        return only(n for n,m in wires.items() if covers(m,contact))

    gate_contact = only(c for c in ct if any(covers(p,c) for p in po))
    bridge = only(p for p in po if covers(p,gate_contact))
    devices = []
    for active in od:
        poly = only(p for p in po if hit(p,active))
        require(hit(poly,bridge) and poly[1]<active[1] and poly[3]>active[3],
                'gate connection')
        left,right = sorted(c for c in ct if covers(active,c))
        require(left[2]<poly[0] and right[0]>poly[2], 'contact placement')
        require(covers(nw[0],active) or not hit(nw[0],active),'partial well')
        kind,body = ('pch','vdd') if covers(nw[0],active) else ('nch','0')
        devices.append(f'M{kind[0]} {net(right)} {net(gate_contact)} {net(left)} '
                       f'{body} {kind} W={active[3]-active[1]:g}u L={poly[2]-poly[0]:g}u')
    return sorted(devices), wires


def compare(devices, ref):
    require(devices == sorted(ref.splitlines()), 'LVS mismatch')


def pex(devices,wires):
    # One lumped R and C per straight track. Keep body ties ideal.
    lines = []
    for line in devices:
        fields = line.split()
        fields[1:4] = ['wire_'+n for n in fields[1:4]]
        lines.append(' '.join(fields))
    for n,(x,y,u,v) in wires.items():
        width,length = sorted([u-x,v-y])
        lines += [f'R{n} {n} wire_{n} {length/width*2:g}',
                  f'C{n} wire_{n} 0 {length*width*0.5:g}f']
    return '\n'.join(lines)


def expect_failure(fn, reason):
    try:
        fn()
    except ValueError as exc:
        require(str(exc)==reason, str(exc))
        print('Detected',reason)
    else:
        raise RuntimeError('missed '+reason)


ref = Path('inv.inc').read_text().strip()
pre = simulate('pre',ref)
layers = [[] for _ in range(5)]
for line in Path('shapes.txt').read_text().splitlines():
    _,layer,box = line.split(maxsplit=2)
    layers[int(layer)-1].append(tuple(map(float,re.findall(r'-?[\d.]+',box))))
devices,wires = extract(layers)
compare(devices,ref)
print('DRC/LVS PASS',devices)
bad = [layer.copy() for layer in layers]
bad[3][0] = (0,0,0.1,1)
expect_failure(lambda: extract(bad),'DRC width')
expect_failure(lambda: compare(devices,ref.replace('W=1u','W=3u')), 'LVS mismatch')
post = simulate('post',pex(devices,wires))
require(post>pre,'expected increased delay with fixture RC')
print('PASS')
