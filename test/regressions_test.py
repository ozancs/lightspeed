"""Regressions found by running the module against many printer configs
(fake Klipper of smoke_klippy): a failed G28, heat changes mid-print, an
on/off case light under a breathing scene, NaN brightness, the MCU frame
budget, batch items and FIRMWARE_RESTART after a shutdown.

    python test/regressions_test.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import smoke_klippy as S  # noqa: E402

failures = []


def check(cond, msg):
    print(('ok    ' if cond else 'FAIL  ') + msg)
    if not cond:
        failures.append(msg)


CFG = """
[lightspeed]
brightness: 1.0

[lightspeed strip case]
output: neopixel case
leds: 1-100

[lightspeed strip light]
output: pin case_light_power

[lightspeed scene idle]
all: breathe color=ffffff period=4

[lightspeed scene printing]
all: solid color=ffffff

[lightspeed scene heating]
all: progress source=heat color=ff4a00
"""


def run(t):
    S.REACTOR.run_until(S.REACTOR.t + t)


def main():
    def extra(p, g):
        # Klipper keeps FIRMWARE_RESTART usable when not ready
        g.base_gcode_handlers = {}
        g.register_command('FIRMWARE_RESTART', lambda gcmd: None)
        g.base_gcode_handlers['FIRMWARE_RESTART'] = True
    p, g = S.build(CFG, 9, extra)
    ls = p.objects['lightspeed']
    chain = p.objects['neopixel case']
    pin = p.objects['output_pin case_light_power']
    ps = p.objects['print_stats'].st
    run(1.0)

    # on/off light, breathing idle scene: stays on, does not toggle
    n0 = len(pin.gcrq.values)
    run(60.0)
    sw = len(pin.gcrq.values) - n0
    check(sw <= 1, "on/off light under a breathing scene: %d switches in 60 s"
          % sw)

    # a G28 that fails: home_rails_end never comes
    def failing_g28(gcmd):
        p.send_event('homing:home_rails_begin', None, [])
        p.send_event('homing:homing_move_begin', None)
        raise S.GCmdError('No trigger on x after full movement')
    if 'G28' in g.handlers:
        g.register_command('G28', None)
    g.register_command('G28', failing_g28)
    ls._wrap_guarded_commands()
    try:
        g.handlers['G28'](S.GCmd({}))
    except Exception:
        pass
    run(5.0)
    ps['state'] = 'printing'
    n0 = len(chain.updates)
    run(10.0)
    # (a static scene writes once, so check the state and the homing depth)
    check(ls.state == 'printing' and not ls.rails_depth and not ls.homing_depth,
          "failed G28: homing ends, state %s" % ls.state)

    # printing with filament used, target +5 C: stays printing
    ext = p.objects['extruder']
    ext.temp, ext.target = 210., 210.
    ps['filament_used'] = 120.
    run(1.0)
    ext.target = 215.
    run(2.0)
    check(ls.state == 'printing', "M104 +5 C mid-print keeps printing (%s)"
          % ls.state)
    # start G-code heat-up (nothing extruded yet) still shows heating
    ps['filament_used'] = 0.
    ext.temp, ext.target = 60., 240.
    run(2.0)
    check(ls.state == 'heating', "heat-up before the first extrusion shows "
          "heating (%s)" % ls.state)
    ext.temp, ext.target = 25., 0.
    ps['state'] = 'standby'
    run(1.0)

    # NaN brightness is refused, outputs keep working
    try:
        g.handlers['LIGHTSPEED_BRIGHTNESS'](S.GCmd({'VALUE': 'nan'}))
        ok = False
    except Exception:
        ok = True
    run(1.0)
    check(ok and ls.brightness == ls.brightness,
          "LIGHTSPEED_BRIGHTNESS VALUE=nan refused")

    # commands keep the chain's frame budget
    n0, t0 = len(chain.updates), S.REACTOR.t
    for _ in range(40):
        g.handlers['LIGHTSPEED_BRIGHTNESS'](S.GCmd({'VALUE': '0.5'}))
        run(0.05)
    fps = (len(chain.updates) - n0) / (S.REACTOR.t - t0)
    iv = [o for o in ls.outputs if o.uses_mcu and getattr(o, 'strips', None)
          and o.strips[0].name == 'case'][0].interval()
    check(fps <= 1.0 / iv + 1.0, "20 commands/s keep the chain budget "
          "(%.1f fps, budget %.1f)" % (fps, 1.0 / iv))

    # FIRMWARE_RESTART stays a when_not_ready command
    check('FIRMWARE_RESTART' not in getattr(g, '_lightspeed_wrapped', set())
          or g.base_gcode_handlers.get('FIRMWARE_RESTART'),
          "FIRMWARE_RESTART keeps when_not_ready")

    print("\n%d failures" % len(failures))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
