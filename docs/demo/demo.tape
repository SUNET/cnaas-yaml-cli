# Demo video for the README, rendered with VHS (https://github.com/charmbracelet/vhs):
#
#   docs/demo/setup.sh
#   vhs docs/demo/demo.tape
#
# Set CYC to the command that starts the CLI, ex: ~/git/cnaas-yaml-cli/install.sh

Output docs/demo/demo.webm

Set Shell "bash"
Set FontSize 20
Set Width 1200
Set Height 700
Set Padding 20
Set TypingSpeed 60ms
Set Theme "Builtin Dark"

# start the CLI in the demo repo, off camera
Hide
Type "export PS1='$ ' && cd /tmp/cnaas-demo/settings && clear && ${CYC:-~/git/cnaas-yaml-cli/install.sh}" Enter
Sleep 3s
Show

# 1. files, then fields from the datamodel
Type "set " Sleep 300ms Tab Sleep 1.5s
Type "gl" Tab Sleep 1s
Type "ba" Tab Sleep 1s
Tab Sleep 2s

# 2. docs and type of a field, then set it
Type "domain_" Tab Sleep 500ms
Tab Sleep 2.5s
Type "campus.example.com" Sleep 500ms Enter
Sleep 1.5s

# 3. validation: a vlan must be a number
Type "set global/base_system.yml dot1x_fail_vlan guest" Sleep 500ms Enter
Sleep 3s
Type "n" Enter
Sleep 1s
Type "set global/base_system.yml dot1x_fail_vlan 13" Sleep 500ms Enter
Sleep 1.5s

# 4. lists: an interface by name, ifclass completes the port templates
Type "set dev" Tab Sleep 500ms
Type "sw1/interfaces.yml " Tab Sleep 1.5s
Type "Eth" Tab Sleep 1.5s
Type "2 " Tab Sleep 1.5s
Type "ifc" Tab Sleep 500ms
Type "port" Tab Sleep 1.5s
Tab Sleep 2s
Type "printer" Sleep 500ms Enter
Sleep 1.5s

# 5. review and commit (the yaml check runs first)
Type "diff" Enter
Sleep 4s
Type "commit" Enter
Sleep 2s
Type "Demo: new domain name, guest vlan and printer port" Sleep 500ms Enter
Sleep 3s

Type "quit" Enter
Sleep 1s
