#!/bin/sh
# Updates the app on the server (ADR-0015, ADR-0016). A timer runs it every
# 5 minutes (eyeson-update.timer): if GitHub has a new image of the backend
# (core) or of the Next.js frontend (web), it pulls it and restarts that
# service; otherwise it does nothing.
#
# The frontend (web) only runs on the server when the .env has
# COMPOSE_PROFILES=web (ADR-0016): without it, the script only takes care of
# the backend.
#
# The server pulls, GitHub never gets into the server: no port or key is
# open to the outside for deployments.
#
# If a new version does not answer within 3 minutes (database unreachable,
# failed migration...) the previous one comes back and the faulty version is
# recorded, so the timer does not try it again until a newer one is out.
#
# Everything lives inside main(), called only on the last line: the shell
# reads the whole file before running it. This matters because "git pull"
# below may rewrite this very file while it runs.
set -eu

BASE=/opt/eyeson
REGISTRY=ghcr.io/everyeyesdev
cd "$BASE"

# The image of each service, as in compose.yaml.
image_of() {
	echo "$REGISTRY/eyeson-$1:main"
}

# Where the discarded version of each service is recorded.
discard_file() {
	echo "discarded-$1"
}

# The image the service is using right now (empty on the first start). The
# comparison is against this one, not the one pulled on the previous run: if
# an update was postponed, the new image is already on the server but the
# service does not use it yet.
# Several containers may share the same label (an interrupted recreate leaves
# a renamed one behind, a `docker compose run` without --rm another): the
# running one counts, and only if none is running, the first stopped one.
running_image() {
	container=$(docker compose ps -q "$1" | head -n 1)
	if [ -z "$container" ]; then
		container=$(docker compose ps -a -q "$1" | head -n 1)
	fi
	if [ -n "$container" ]; then
		docker inspect --format '{{.Image}}' "$container"
	fi
}

main() {
	# The configuration (compose.yaml, Caddyfile, nightly reboot) comes from
	# the repository. If the Caddyfile changes, Caddy is restarted to reload it.
	caddyfile_before=$(sha256sum repo/deploy/Caddyfile)
	git -C repo pull --ff-only --quiet
	if [ "$caddyfile_before" != "$(sha256sum repo/deploy/Caddyfile)" ]; then
		docker compose restart caddy
	fi

	# Automatic reboot after security updates (ADR-0016).
	if ! cmp -s repo/deploy/apt/52eyeson-reboot /etc/apt/apt.conf.d/52eyeson-reboot; then
		install -m 644 repo/deploy/apt/52eyeson-reboot /etc/apt/apt.conf.d/52eyeson-reboot
	fi

	# The services to update: the backend always, the frontend only if its
	# profile is on in the .env (compose only lists the active services).
	services=$(docker compose config --services | grep -x -e core -e web || true)

	changed=""
	for service in $services; do
		image=$(image_of "$service")
		discard=$(discard_file "$service")
		before=$(running_image "$service")
		docker compose pull --quiet "$service"
		after=$(docker image inspect --format '{{.Id}}' "$image")
		if [ "$before" = "$after" ]; then
			continue
		fi
		if [ -f "$discard" ] && [ "$(cat "$discard")" = "$after" ]; then
			echo "$service: version $after already discarded, staying on the previous one."
			if [ -n "$before" ]; then docker tag "$before" "$image"; fi
			continue
		fi
		changed="$changed $service"
		# Service names are fixed (core, web): eval is safe here.
		eval "before_$service=\$before after_$service=\$after"
	done

	if [ -z "$changed" ]; then
		# No new version: only apply configuration changes, if any.
		docker compose up -d --remove-orphans
		exit 0
	fi

	# A FIC import is running (ADR-0006): restarting the backend would cut
	# it off and the year would have to be imported again. Try again on the
	# next run. If the command does not exist (old version) or the backend is
	# down, the answer is "no" and the update goes ahead.
	case " $changed " in
	*" core "*)
		if [ -n "${before_core:-}" ] && docker compose exec -T core python -m app.cli import-running >/dev/null 2>&1; then
			echo "FIC import running: updating on the next run."
			exit 0
		fi
		;;
	esac

	echo "New version for:$changed"
	if docker compose up -d --wait --wait-timeout 180 --remove-orphans; then
		echo "Update succeeded."
		docker image prune -f >/dev/null
		exit 0
	fi

	rolled_back=""
	for service in $changed; do
		eval "before=\${before_$service:-} after=\${after_$service}"
		if [ -z "$before" ]; then
			# First start: there is no previous version to go back to, and the
			# problem is usually in the configuration (.env), not the version.
			# It is not discarded: once the .env is fixed, the next run tries
			# it again.
			echo "$service does not answer on first start: check the .env and the logs (docker compose logs $service)." >&2
			continue
		fi
		echo "$service: the new version does not answer, going back to the previous one." >&2
		echo "$after" > "$(discard_file "$service")"
		docker tag "$before" "$(image_of "$service")"
		rolled_back="$rolled_back $service"
	done
	if [ -n "$rolled_back" ]; then
		docker compose up -d --wait --wait-timeout 180
	fi
	exit 1
}

main "$@"
