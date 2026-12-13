"""Static completion scripts built from the actual argument parsers."""
import re


def generate(shell, parsers):
    words = {}
    for name, parser in sorted(parsers.items()):
        opts = set(parser._option_string_actions)
        for arg in parser._actions:
            if arg.choices and not arg.option_strings:
                opts.update(map(str, arg.choices))
        words[name] = " ".join(sorted(w for w in opts if re.fullmatch(r"[-\w.]+", w)))
    commands = " ".join(words)
    if shell == "fish":
        lines = [f"complete -c localbench -n '__fish_use_subcommand' -a '{commands}'"]
        for name, flags in words.items():
            for flag in flags.split():
                item = "-l " + flag[2:] if flag.startswith("--") else "-a " + flag
                if not flag.startswith("-") or flag.startswith("--"):
                    lines.append(f"complete -c localbench -n '__fish_seen_subcommand_from {name}' {item}")
        return "\n".join(lines)
    cases = "\n".join(f"    {cmd}) choices='{opts}' ;;" for cmd, opts in words.items())
    if shell == "zsh":
        return f"""#compdef localbench
_localbench() {{
  local choices='{commands}'
  case "$words[2]" in
{cases}
  esac
  if [[ $CURRENT -le 2 ]]; then choices='{commands}'; fi
  compadd -- ${{=choices}} || _files
}}
compdef _localbench localbench"""
    return f"""_localbench() {{
  local choices='{commands}'
  case "${{COMP_WORDS[1]}}" in
{cases}
  esac
  if (( COMP_CWORD <= 1 )); then choices='{commands}'; fi
  COMPREPLY=( $(compgen -W "$choices" -- "${{COMP_WORDS[COMP_CWORD]}}") )
}}
complete -o default -F _localbench localbench"""
