"""Why is the drone stuck on "Waiting for estimator to find position..."?

    uv run python dev_scripts/estimator_check.py

Keep the drone still on the floor where it will take off. Prints, twice a
second for 15 s:

    squal   Flow deck surface quality, 0-255. Under ~20 the camera cannot see
            the floor well enough (shiny, plain, dark floor, or a dirty lens).
    flow    Flow deck motion counts; should be near 0 while the drone is still.
    z       Height from the downward range sensor, in mm.
    varX/Y/Z  Kalman position uncertainty. The takeoff wait finishes once these
            stop changing. If varX/varY keep growing, the flow data is not used.

Nothing here makes the drone move.
"""

import time

import cflib.crtp
from cflib.crazyflie import Crazyflie
from cflib.crazyflie.log import LogConfig
from cflib.crazyflie.syncCrazyflie import SyncCrazyflie
from cflib.crazyflie.syncLogger import SyncLogger

URI = "radio://0/80/2M/E7E7E7E7E7"
SECONDS = 15


def main():
    cflib.crtp.init_drivers()
    with SyncCrazyflie(URI, cf=Crazyflie(rw_cache="./cache")) as scf:
        cf = scf.cf
        print("Flow deck detected:", cf.param.get_value("deck.bcFlow2"))
        print("Estimator (2 = Kalman):", cf.param.get_value("stabilizer.estimator"))
        cf.param.set_value("kalman.resetEstimation", "1")
        time.sleep(0.1)
        cf.param.set_value("kalman.resetEstimation", "0")

        log = LogConfig(name="estimator_check", period_in_ms=500)
        for name, kind in [
            ("motion.squal", "uint8_t"),
            ("motion.deltaX", "int16_t"),
            ("motion.deltaY", "int16_t"),
            ("range.zrange", "uint16_t"),
            ("kalman.varPX", "float"),
            ("kalman.varPY", "float"),
            ("kalman.varPZ", "float"),
        ]:
            log.add_variable(name, kind)

        end = time.time() + SECONDS
        with SyncLogger(scf, log) as logger:
            for _, d, _ in logger:
                print(
                    f"squal {d['motion.squal']:3d}  "
                    f"flow ({d['motion.deltaX']:+4d},{d['motion.deltaY']:+4d})  "
                    f"z {d['range.zrange']:4d} mm  "
                    f"varX {d['kalman.varPX']:.5f}  varY {d['kalman.varPY']:.5f}  "
                    f"varZ {d['kalman.varPZ']:.5f}"
                )
                if time.time() > end:
                    break


if __name__ == "__main__":
    main()
