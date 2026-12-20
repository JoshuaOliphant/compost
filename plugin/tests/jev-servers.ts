// ABOUTME: The server, model and key the Jev scripts (jevtools/core.py server_for) and the skill-drift hook (serverFor) choose, case by case, and the one request both send.
// ABOUTME: Everything after `export default` must stay plain JSON, because the Python suite parses it.
export default {
  "servers": [
    {"name": "the option goes to TypeSafe for jev-latest", "base": null, "model": null, "key": "k",
     "server": {"url": "https://api.typesafe.ai", "model": "jev-latest", "key": "k"}},
    {"name": "without the option TypeSafe is not asked", "base": null, "model": null, "key": null, "server": null},
    {"name": "an empty option is no option", "base": "https://api.typesafe.ai/", "model": "jev-latest", "key": "", "server": null},
    {"name": "an empty model is the default", "base": "", "model": "", "key": "k",
     "server": {"url": "https://api.typesafe.ai", "model": "jev-latest", "key": "k"}},
    {"name": "an HTTPS server elsewhere gets the option", "base": "https://decisions.example.com", "model": "laya", "key": "k",
     "server": {"url": "https://decisions.example.com", "model": "laya", "key": "k"}},
    {"name": "a plain-HTTP address elsewhere gets the placeholder", "base": "http://192.168.1.20:11435", "model": "laya", "key": "k",
     "server": {"url": "http://192.168.1.20:11435", "model": "laya", "key": "local"}},
    {"name": "a plain-HTTP name elsewhere gets the placeholder", "base": "http://ollaya.lan:11435", "model": "laya", "key": "k",
     "server": {"url": "http://ollaya.lan:11435", "model": "laya", "key": "local"}},
    {"name": "an address just past 127/8 is elsewhere", "base": "http://128.0.0.1:11435", "model": "laya", "key": "k",
     "server": {"url": "http://128.0.0.1:11435", "model": "laya", "key": "local"}},
    {"name": "another server without the option gets the placeholder", "base": "http://localhost:11435/", "model": "laya", "key": null,
     "server": {"url": "http://localhost:11435", "model": "laya", "key": "local"}},
    {"name": "localhost gets the option, its trailing slashes dropped", "base": "http://localhost:11435//", "model": "laya", "key": "k",
     "server": {"url": "http://localhost:11435", "model": "laya", "key": "k"}},
    {"name": "localhost in capitals is this machine", "base": "http://LOCALHOST:11435", "model": "laya", "key": "k",
     "server": {"url": "http://LOCALHOST:11435", "model": "laya", "key": "k"}},
    {"name": "localhost with a trailing dot is a name, not this machine", "base": "http://localhost.:11435", "model": "laya", "key": "k",
     "server": {"url": "http://localhost.:11435", "model": "laya", "key": "local"}},
    {"name": "127.0.0.1 is this machine", "base": "http://127.0.0.1:11435", "model": "laya", "key": "k",
     "server": {"url": "http://127.0.0.1:11435", "model": "laya", "key": "k"}},
    {"name": "all of 127/8 is this machine", "base": "http://127.255.255.254:11435", "model": "laya", "key": "k",
     "server": {"url": "http://127.255.255.254:11435", "model": "laya", "key": "k"}},
    {"name": "127.1 is this machine", "base": "http://127.1:11435", "model": "laya", "key": "k",
     "server": {"url": "http://127.1:11435", "model": "laya", "key": "k"}},
    {"name": "a hex 127.0.0.1 is this machine", "base": "http://0x7f.1:11435", "model": "laya", "key": "k",
     "server": {"url": "http://0x7f.1:11435", "model": "laya", "key": "k"}},
    {"name": "an octal 127.0.0.1 is this machine", "base": "http://0177.0.0.1:11435", "model": "laya", "key": "k",
     "server": {"url": "http://0177.0.0.1:11435", "model": "laya", "key": "k"}},
    {"name": "127.0.0.1 as one number is this machine", "base": "http://2130706433:11435", "model": "laya", "key": "k",
     "server": {"url": "http://2130706433:11435", "model": "laya", "key": "k"}},
    {"name": "127.0.0.1 with a trailing dot is this machine", "base": "http://127.0.0.1.:11435", "model": "laya", "key": "k",
     "server": {"url": "http://127.0.0.1.:11435", "model": "laya", "key": "k"}},
    {"name": "an address with letters after it is a name, not this machine", "base": "http://127.0.0.1x:11435", "model": "laya", "key": "k",
     "server": {"url": "http://127.0.0.1x:11435", "model": "laya", "key": "local"}},
    {"name": "an address with a space after it is not this machine", "base": "http://127.0.0.1 x:11435", "model": "laya", "key": "k",
     "server": {"url": "http://127.0.0.1 x:11435", "model": "laya", "key": "local"}},
    {"name": "::1 is this machine", "base": "http://[::1]:11435", "model": "laya", "key": "k",
     "server": {"url": "http://[::1]:11435", "model": "laya", "key": "k"}},
    {"name": "::1 written out is this machine", "base": "http://[0:0:0:0:0:0:0:1]:11435", "model": "laya", "key": "k",
     "server": {"url": "http://[0:0:0:0:0:0:0:1]:11435", "model": "laya", "key": "k"}},
    {"name": "::1 with a zone gets the placeholder", "base": "http://[::1%25lo0]:11435", "model": "laya", "key": "k",
     "server": {"url": "http://[::1%25lo0]:11435", "model": "laya", "key": "local"}},
    {"name": "a URL no parser reads gets the placeholder", "base": "http://[::1x]:11435", "model": "laya", "key": "k",
     "server": {"url": "http://[::1x]:11435", "model": "laya", "key": "local"}},
    {"name": "an IPv4-mapped 127.0.0.1 gets the placeholder", "base": "http://[::ffff:127.0.0.1]:11435", "model": "laya", "key": "k",
     "server": {"url": "http://[::ffff:127.0.0.1]:11435", "model": "laya", "key": "local"}}
  ],
  "request": {
    "model": "winnow:e4b",
    "question": "Is `text` about tests?",
    "sent": {
      "path": "/v1/systemone",
      "authorization": "Bearer local",
      "body": {
        "model": "winnow:e4b",
        "state": {"text": "a"},
        "questions": {"flag": {"type": "noul", "instructions": "Is `text` about tests?"}}
      }
    },
    "response": {
      "model": "winnow:e4b",
      "answers": {"flag": {"type": "noul", "noul": 0.3}},
      "usage": {"input_tokens": 7, "output_tokens": 0}
    }
  }
}
