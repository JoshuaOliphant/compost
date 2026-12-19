# ABOUTME: SessionStart hook: copies the typesafe_api_key userConfig option into Claude's shell, so the Jev scripts the
# ABOUTME: skills run reach it. Claude Code gives the option to hooks but not to the Bash tool, and shows skills a placeholder.
[ -n "${CLAUDE_ENV_FILE:-}" ] || exit 0
if [ -z "${CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY:-}" ]; then
  # An env file kept from an earlier session can still export a key the user has since removed.
  printf 'unset CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY\n' >> "$CLAUDE_ENV_FILE"
  exit 0
fi
quoted=$(printf '%s' "$CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY" | sed "s/'/'\\\\''/g")
printf "export CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY='%s'\n" "$quoted" >> "$CLAUDE_ENV_FILE"
