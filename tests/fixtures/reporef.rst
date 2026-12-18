Trimmed copy of the CNaaS docs/reporef/index.rst used by tests.

- ntp_servers: List of

  * host: IP address or hostname of NTP server

- dot1x_multi_host: Allow multiple hosts on dot1x ports. Defaults to false.

- domain_name: DNS domain name used by devices.

- interfaces: List of

  * ifclass: Interface class, one of: downlink, fabric, custom, mirror, port_template_*
  * tagged_vlan_list: List of VLAN IDs or ranges to tag on the interface.

- vrfs: List of

  * groups: A list of groups this VRF should be provisioned on.
