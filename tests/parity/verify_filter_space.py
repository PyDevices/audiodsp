# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Check filter, reverb and delay PCM against the same runtime at ee6d17e.

Run with the installed wheel, or pass --micropython PATH --precision float
(or double) for a unix build. verify_dsp and verify_graph catch disagreement
between interpreters. This also catches a shared kernel moving them together.

The two filter_space probes hash the PCM directly. Reuse the existing block
checksums and graph sample dumps for paths those probes already exercise.
"""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROBES = (
    "biquad_component", "filter_f32", "filter_f32_move", "ladder", "sampler",
    "echo_filter", "echo_short_line", "delay_time", "freeverb_filter", "tank",
    "convolve", "feedback_delay", "feedback_delay_frames", "feedback_delay_options",
    "effects_component", "flanger", "granular_pitch_shift",
)
# Keep only the relevant wires. Other nodes can gain cases independently.
WIRES = {
    "graph_nodes": ("phaser", "biquad_", "tp_", "od_", "lpg_", "acid_", "spring_", "rotary_"),
    "graph_carry": ("ladder", "biquad", "delay_"),
}

# MicroPython unix double is the common value wherever the builds agree.
BASELINE = {
    "hot": "fab8b59e9b7b6bcda1524bb87e882366c2f277ae7acea6850dd271b321f0b72d",
    "partial": "93fd51ff2cec51dab02cba6921661cf105d77ab171aae67efab8f2425cdaf5f8",
    "assign": "73130d23a4a1d413b4ac7d3eb8a99aecc4e76ee3edf13639b0bd1b4ca981e665",
    "repeat-low": "cf3b52e611c6f8028396026cd9ce5b3dd4dc52567194363919ba9373f2a0b263",
    "repeat-high": "9311643528c03c7457057781be3c57f89088372d7eecd98d22f3ec25ee30ec08",
    "repeat-band": "ad03a0f18717859e8d01e0763709400ad3412a829eaf42a0bec53b1d065105c9",
    "repeat-notch": "f5137181bf5f6ec4058ef9864f8c649f623b7216c3a1a94dfa6257b051e03e8f",
    "repeat-peak": "aefc6c265df6cdc1c966c423664498f315a42d78d16a1196f5e7afaf12b6d6f2",
    "repeat-bass": "3ed6463516cb75cec66be5ff83b72752797391fff009ddc9e3336dd0bb9f8fcf",
    "repeat-treble": "0537b106f099a9cef1a08cf7df3c32b565adf459a9a5423cc690c2b327789e4d",
    "shift-fast": "99c63b0fb1e7ba2a554b818cb9e12333b4ba121a5d706b140270917e5241b414",
    "shift-filtered": "9b2992e857907ebf916c8fe1f03dd0f41f1bf3ea68612ac5acd6bd0b0a166b97",
    "format-b": "ceaadb65e8022617706256063278249023ebfba91aa47dd703a3c9a426b333a6",
    "format-B": "64968b2dc31c3b9480557cf0c6ecb79ff6370a4c92024bf55ed1ea25a94ab29a",
    "format-H": "68d719792ec3f9689acc38415b813015f7492242764439d822506eefe4868726",
    "delay-wrap": "916cfbb9446cc5b3ffec8c628610c4c1df9ed309eeebe68367ecbc10f0493168",
    "room-zero-bare": "fb6a3cf4a020798979684a0573a9c86391f180017ef196510a1e3e3578cdb2b5",
    "room-zero-unity": "fb6a3cf4a020798979684a0573a9c86391f180017ef196510a1e3e3578cdb2b5",
    "room-tiny-bare": "fb6a3cf4a020798979684a0573a9c86391f180017ef196510a1e3e3578cdb2b5",
    "room-tiny-unity": "fb6a3cf4a020798979684a0573a9c86391f180017ef196510a1e3e3578cdb2b5",
    "room-small-bare": "fdf8e2f45108c6d4dd3fb7b4a0726384f1b2e23400ecbffa1aa9ddc21fed0d2e",
    "room-small-unity": "fdf8e2f45108c6d4dd3fb7b4a0726384f1b2e23400ecbffa1aa9ddc21fed0d2e",
    "room-stereo": "23cb18f20295563c2aa1c48ff8b3645e3096bcb36ba3d28c2d5e090ab363f9a5",
    "tank-wrap": "20926ff2c8eca6e8fe134655c495e60f18be345b384a60748884078254dc3e0b",
    "FBDELAY": "e974764242fcb703998b93a24d35e7c0df632e39b0afb12ab6b98edb782718f9",
    "BIQUAD-0": "c5675dc1ab9e596182b75f63c7a1ad3bd96817d3e281a4b1d7bc4a5fd8c294ed",
    "BIQUAD-1": "6dcd8b60e48665d756b92432f968e094679633880d9cf19447eb6558803b1450",
    "BIQUAD-2": "8861211e43f97a27ad81e9a965eca62e96edfa01a1924d6376cea7a87f9377d2",
    "BIQUAD-3": "cd42018fa44dfa2a29526ddff1fa4c4d6c0bf374152d0389e0b75a34422258b4",
    "BIQUAD-4": "de8d9e3213513dd37b88a6c057b9bea509dc465228844e9897fe9332e50bdc05",
    "BIQUAD-5": "2b357031232e8dfd4d73feafcf083c4903b3e2fd42fd3673fc8c6dd9b0c03b72",
    "BIQUAD-6": "549f4925d32f4ee78e7f5303424da251d187e5d5aebffec8150d2b0453ce3ce0",
    "biquad_component": "ba714db8258234503040abe5607e8eed8fbdc6d08892d36df7a489e958aea048",
    "filter_f32": "6cc9ce27984fe3905d97d4117937f9cf17730402fc323b4d53f989989f4deebd",
    "filter_f32_move": "7add90391a6d58865db275fb9ff546212cd7a7f18de070b3580fc6d6685fbcbb",
    "ladder": "d2f04085c11a0217b010ce57ecea681e8f05b02876d2de183d427a15f114b942",
    "sampler": "044481044e52a433cf89de5b1f5769c10f4feefd842fd1c58ec61e79dec73f6b",
    "echo_filter": "b51a2c249eaca7f57c0699f10e4d3e54bab85280ea0a6bbca68a696fdc8dd0df",
    "echo_short_line": "c34143ccdf6b9bb20f60efb8048cbde8b14bdd2707f0f91817e3b5517f3a53a4",
    "delay_time": "f3e38b73191fc7d3684692b8b1eaeb6401d1c900d334f0308d1e2f1af74a1ec4",
    "freeverb_filter": "08845487abe7b8168aa62da2d96315b2ad0139ef70c5a14328166f1415ae9fe2",
    "tank": "e7a487fc31332b75447c3b1117ee794d9193d764dfafc7770e6e6de90db437db",
    "convolve": "33a60eec843c1af3955b24a05a2b1b8a7d989609cbbe8d1d17e95363502abb25",
    "feedback_delay": "8f4e744196f877b1ca75cf6812b394081292801960787baab68808a2158ec2e7",
    "feedback_delay_frames": "7aa5894de5827c78ba64d9eadb81b1bc185a2960f2dd86854827f3ddfb0ba4cf",
    "feedback_delay_options": "4b4810e50dfc20b13e137c4da5abe4ecf1d5676b46bda049e86927766bfb098a",
    "effects_component": "83511488394db074b20594643475bc70d93cabcddb9b615135cd0168302ac6e0",
    "flanger": "824037d7aeeae3fbf30bd70c94814c37b8692c6c67d4902482e9b0adf01b6bc0",
    "granular_pitch_shift": "dda3655b568655f3e5981513c3e48c69c900e75bd7c665a4d120e3d5afcdbb76",
    "graph_nodes/phaser": "13ecc37bf14d867ffa312dfcbb8b1fa12ed235fef7b99fc414bf053b8ff4d641",
    "graph_nodes/biquad_": "3f02f928c849b2694d1aa031ee43df061c819184a804f9dffdee90a12b127026",
    "graph_nodes/tp_": "4ae1a821849e31ad78db6977fd55501c8c4774df19291e11b59956dd587484b4",
    "graph_nodes/od_": "cdb1f8e53ad1b807739a5b160a128288b85aa7824624b0ba612664f45077302d",
    "graph_nodes/lpg_": "5f04a1deb48e8cf82445130bc5bf803883373a3b98e46330b4e0283dfb6af310",
    "graph_nodes/acid_": "b3849792534925d12246b32acda00b02a0b59ec87a012ebdd542485c8d50035c",
    "graph_nodes/spring_": "5d07128393c2ad6691bd8bf5f34615011a1724dfdee67684124a5c3bc5ba756a",
    "graph_nodes/rotary_": "be04fcb4df5e07331550ac20f48bd3208cbe7bc2dabae9477def971de163d346",
    "graph_carry/ladder": "261c7c3b2d60a84bffecafd0aed447f2c72841ca89e7f6ff1f76ccb34d193eb3",
    "graph_carry/biquad": "8c82a91c3a91a9ee1117187a61bae6147b1da456211166eaaff6e2eb6edbeb6a",
    "graph_carry/delay_": "909d2ce2f2d5756663538f6b87342bc4e8927db388c664cba0238e1c5a5e69c6"
}

# Each difference is exact, including the single-precision biquads and
# filtered Echo. The cross-runtime gate keeps its separate line limits.
DIFFERENCES = {
    "double": {},
    "float": {
        "hot": "ecda43b56020fdfcb2c1505ad5c0d7ba20df7b422eb50460dba9092f5a490e4e",
        "partial": "e2ff1080b63516d08b56b2b6fa19bb4f7eb7a8635a5589b37c984e6a3913d2a5",
        "assign": "dee2f55aa3a56ae5c74a4a16c0de124912a2c8a54b4a273205fca9c8812cf756",
        "repeat-low": "69dfc2336fa706f12b7fe2df933df3258f7694b964607251a3bbe460fb67e6ea",
        "repeat-high": "607c1ad4ab74fdd3f72d753e3ed4de5b8b3d4e8d67279d7606557206e1983601",
        "repeat-band": "c409a5d624d4ac116340a0804d7cc387459c72c0d77566c65be604b0fdb1035b",
        "repeat-notch": "c55bcd28eb026c8fee3d68b45f5f315fc31a44295bf48e961a93d466f7c4f04c",
        "repeat-peak": "25156ff55c0399a4f550f639c6f6c9367b5ac30effeecfb695ef93d5a0d75af6",
        "repeat-bass": "ba31d68c537e325782d94385b31e526a300950cd82a4ac64dec69075cd9f598b",
        "repeat-treble": "a2ad6591d1774598e135193b8f6b7c1a00aafa52e9c9f9ad59ca26921756c6af",
        "shift-filtered": "a85bb7056de0a79a36275af973320dc14e4c82da6c1e0d01977be244c8f16066",
        "room-stereo": "0b4202d2b34367501083a30bd63454020908cf3f186569ba13887d5c4d2ce6ff",
        "biquad_component": "c2820893328ffc89acf6f07555f6053300120940a9f8c9d7bbbafa1b4318559e",
        "echo_filter": "90181275a75d81c2560ed87cbc7fe2db9add8e615c0039b98103895f018e06bc",
        "effects_component": "d35bf581a4072c97372943b67a6f67d64358991b2956a99c680704b6cb7263b5"
    },
    "cpython": {
        "hot": "bdf7a659ba93d37ec8746e066d06b8dcdec88906ed3d4d293c9891379362fd9a",
        "partial": "b527bd9b43b35ce379fae4ef4f7edc7d29348054e77229b3d36a5cb2d9e60f1c",
        "assign": "f9f7531d41301db65a53ab85af7abf7a8f71f517626bfbda879b366495caa3ed",
        "repeat-high": "380a7bb4e9fb2a1b91649859c2e9e466f79eaf5581de52af291da3e2e70e8e06",
        "repeat-notch": "1bc7e9b90a8c1eababd2cd3ad0c3119167159bce6180ab593e8cb1d08b355e17",
        "repeat-peak": "7dbbaf33050e84cafc2ccb3d0fd697a43558db594114d5fdf65754ed519985d2",
        "repeat-bass": "c934b24d2fbcfb19e8ae982877d7fa9ca42a2cd0e82a0fd814997b12fb7cd303",
        "repeat-treble": "7a4f047822f8610da7bc9df028ca031b55a1151f28d876bf0fc3f80b4da65518",
        "shift-fast": "83aa28a579b8414f1245de8a2a45eaea1ffe8d74f0037c15b72b8787087f73cb",
        "shift-filtered": "c1a8fa48c7e73538bbd2f351b6a7fc24e312d0fd13dc61543a1bf07b34e506e1",
        "format-b": "660e3cb67e08be25627359fae20fc5ec2148a13458dcde109dc2e4e7fed6bc05",
        "format-B": "b61ccd2826c15afc17d28361e2b465bb816e9ab0a4183d1b764ccd02682f46a5",
        "format-H": "7264875bf5e1b4d930128a766b0379c19ef4a7df3329350a61826d786b319033",
        "room-zero-unity": "fdf8e2f45108c6d4dd3fb7b4a0726384f1b2e23400ecbffa1aa9ddc21fed0d2e",
        "room-tiny-unity": "fdf8e2f45108c6d4dd3fb7b4a0726384f1b2e23400ecbffa1aa9ddc21fed0d2e",
        "room-stereo": "4dcfc20eb693ed4e2abd50ff51774528319b5d53e1f67a8233865eb4017acc4c"
    }
}


def renders(command: list[str]) -> dict[str, str]:
    env = dict(os.environ, MICROPYPATH=f"{ROOT}:{ROOT / 'lib'}")
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "lib"), env.get("PYTHONPATH", "")])

    def run(probe: str, *, fault: bool = False) -> bytes:
        args = ["--fault"] if fault else []
        result = subprocess.run(
            [*command, HERE / f"{probe}_probe.py", *args], cwd=ROOT, env=env,
            stdout=subprocess.PIPE, timeout=60)
        output = result.stdout.replace(b"\r\n", b"\n")
        if fault:
            if result.returncode != 1 or not output.startswith(b"FBDELAY differs at frame "):
                raise SystemExit(f"expected a delay mismatch, got {result.returncode}: {output!r}")
            print(f"Time fault rejected: {output.decode().strip()}")
        elif result.returncode:
            raise SystemExit(f"{probe} failed ({result.returncode}): {output[-500:]!r}")
        return output

    run("graph_filter_space", fault=True)
    actual = {}
    for probe in ("filter_space", "graph_filter_space"):
        for line in run(probe).decode().splitlines():
            name, digest = line.split()
            if name in actual:
                raise SystemExit(f"duplicate render {name}")
            actual[name] = digest

    for probe in PROBES:
        output = run(probe)
        if probe == "effects_component":
            output = b"".join(line for line in output.splitlines(keepends=True)
                              if not line.startswith(b"speed "))
        actual[probe] = sha256(output).hexdigest()
    for probe, prefixes in WIRES.items():
        digests = {prefix: sha256() for prefix in prefixes}
        for line in run(probe).splitlines(keepends=True):
            if line.startswith(b"node "):
                wire = line.split(b" ", 3)[2].decode()
                for prefix, digest in digests.items():
                    if wire.startswith(prefix):
                        digest.update(line)
        for prefix, digest in digests.items():
            actual[f"{probe}/{prefix}"] = digest.hexdigest()
    return actual


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--micropython", type=Path)
    parser.add_argument("--precision", choices=("double", "float"))
    args = parser.parse_args()
    if bool(args.micropython) != bool(args.precision):
        parser.error("--micropython and --precision go together")
    command = [sys.executable]
    if args.micropython:
        command = [str(args.micropython.resolve()), "-X", "heapsize=64M"]
    runtime = args.precision or "cpython"
    actual = renders(command)
    expected = BASELINE | DIFFERENCES[runtime]
    for name in sorted(expected.keys() | actual.keys()):
        if actual.get(name) != expected.get(name):
            print(f"{runtime} {name}: expected {expected.get(name)}, got {actual.get(name)}")
    if actual != expected:
        raise SystemExit(1)
    print(f"{runtime}: {len(actual)} filter, reverb and delay renders match ee6d17e")


if __name__ == "__main__":
    main()
