"""Read or change the Development promotion kill switch."""

import argparse

from flagsmith_admin import call, environment, environment_argument, feature_state, listing, project_argument


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("on", "off", "status"))
    environment_argument(parser)
    project_argument(parser)
    args = parser.parse_args()
    base = environment(parser, args)
    flag = next((flag for flag in listing(f"projects/{args.project}/features/?search=promo_kill_switch")
                 if flag["name"] == "promo_kill_switch"), None)
    if not flag:
        parser.error("Run setup_promo.py --apply first.")
    state = feature_state(base, flag["id"])
    if args.action != "status" and state["enabled"] != (args.action == "on"):
        call("PATCH", f"{base}/featurestates/{state['id']}/", {"enabled": args.action == "on"})
        state = feature_state(base, flag["id"])
        if state["enabled"] != (args.action == "on"):
            raise SystemExit("Flagsmith did not publish the requested switch state.")
    print(f"promo_kill_switch {'on' if state['enabled'] else 'off'} (flag {flag['id']})")


if __name__ == "__main__":
    main()
