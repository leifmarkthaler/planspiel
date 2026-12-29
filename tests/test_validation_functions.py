"""The statistics definitions the validation studies use are those the studies were run with.

The studies were run again for 0.5.5 at commit 5ce30b6; their result files are the basis of the tested conditions.
Every definition of planspiel/stats.py that validation.py and validation3.py use, directly or through one another,
is listed here with the SHA-256 of its source text at that commit (docs/validation/validation-functions.md). A
change to one of them means the studies no longer describe the code: run them again, then record the new hashes.
"""
import ast
import hashlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import tree_under_test  # noqa: E402  the package under test: src/planspiel, or the installed distribution

AT_5CE30B6 = {
    "BATCH": "b3758337b17107e152c011f4a2bf4271d16670bfa5a4c86ea68e12e1649c0e3c",
    "BCA_NOT_FINITE": "1c0ba9618b04f9587de998e4def9d6d2f8d02f3cd0c4c8db70d73dbce0cccf47",
    "BOOTSTRAP": "c5cd7774ee8ee1b528022b0c2ce40a531350413fcf84a183bc32f654e85a7baf",
    "BOUNDS_BEYOND": "c564ef270aaa841ce531a573f6fc2f3d9b0552255d0b9d1a31197b256f819218",
    "Cluster": "36971517745c8a7f3763733edc490e2552efe17a480d6be5c693046fbddc9ba8",
    "ESTIMANDS": "71bf27fa945eec0dbac174dfbde66d9f85c389c48d74cc91c42eccbad51c6628",
    "ESTIMATE_UNAVAILABLE": "9754d4cd1f3e18b3afb71078e5fb694c706a0bf9082234755a44ffa8e767f6c3",
    "FEW_CONTRIBUTING": "80bd24184b4f4cb259d68c31d6bbaf7f70aedfb1175b6f23e605726efc1fd2e5",
    "FEW_SEEDS": "132e7856abbfdd8656e318f0a2105adb7b0c2344bafb78ca08752fe88f6ea733",
    "JACKKNIFE_UNAVAILABLE": "14635bea152c45732ae4ffc37ee79b66b5fe131020b5a52c25b982fd72ad054c",
    "NON_FINITE_DIFFERENCE": "93c67aa6191de3ba4c2fa5ab93d825608a1140482c4a4a5c345fcc6757dba438",
    "NON_FINITE_TOTAL": "b17c78de1925f2fb2cfbdae9db8a93c517bd036a78dbf40103ba1e165cebb06d",
    "NON_FINITE_VALUE": "faf643ab6f4c2318b42ffb4c73b15c8a948168b21ce8b998b6f1ae0e0d1132cf",
    "PCG64_GENERATOR": "f6db900336d2b19b35ff1d78a5b5148823fe95c4e77eb32df6273973ec5c176c",
    "PERCENTILE_METHOD": "ed259c2a90670ad3d50142ac240e300d2f9654db8ea059750fd47199a707f38a",
    "PercentileResult": "b4f78ea2618ab5212d3992f3fedd0c8a75474992d68123fae12202725bc0c408",
    "QUANTILE_NOT_FINITE": "c8d264509a0ad3307e8747af77fb51497819f3c6a7df29d3d271a871b119d75b",
    "REPLICATE_UNAVAILABLE": "e14a7cd6a6a7ec3d5b9bd60c8d58350b789f904beea8d251e4114287c6f87bd2",
    "RNG_SEED": "1e7996dd494ad873d14fd5f47e6219db61bf6a73df22f7f894f56b87de0afae0",
    "SUM_BEYOND": "7d73b1869ff2a0287644df7d01f5004029a437a00fab9da78d3fa0d81fd42ec1",
    "Unavailable": "d00daa812c3a006e8687c7549b235427fe647dd4c54d71f715d2b13aecfcf20a",
    "_exact_sum": "7c83e1b0a42dd8cea3f1a548e9d02c203d3f7c75a4b3d7c44924f3949a2b602c",
    "_exact_sums": "7a92a83ca75af2b1676c375149d11dcc294f0327ce20a7fbe01d6de152421ff4",
    "_subject_count": "64060ad6dfc396a008e55f9f4e6d5a395db4ba58a2f7e3310724d8a7860e24ab",
    "bca_interval": "6ca9901448747163ee61f83e8cd613b706ccad0e29c0a53f27dc71f27ab6bec7",
    "bootstrap_details": "5055f071881666ec8c542209634aebca62635965c752a91886bfb068974d1a39",
    "bootstrap_distribution": "e3b4cc156368007fefda2084583492b3af5fd45bf2f73eda4f82cd99b99732e2",
    "bounds_from_values": "5d1fe267564d2bd306d0f19f3e7db94601a8983e4501f1e57b9d423e6162a79e",
    "clusters_of": "8747aaf28dadb8d021dc3980821b0d9ec4339d0150f6379b6bd76da35f75949a",
    "degenerate": "00f46feda3f8686f9a3ebe7af5ea9f48a52039c78c03e7607165037d4b3fc41e",
    "estimate": "09c898b918fcba33f433494d6e2793c8fc8972a31ac7c42cc5fcd755c74c5ffa",
    "percentile_interval": "df0a654a7d93beb89a276314f20054f04b3eee25a7e3e54bfb58d6e6c6bc8526",
    "quantile": "1d8a96013d71d41957065b8cae041a622facf8b64358759b1593096c39aabe27",
    "spread": "02f072993e1aff1050c6e912d94fb5c5f6e5e427bbc61de9472f1911c857cb14",
    "t_details": "be80af41c5dde91d83cf172ef17d71da6c697e8eee7b3f411b722db7a0414a62",
    "t_interval": "93baaa311e90f7934f864582556090e272783ff5a6386c83b502d017a4a6bb94",
    "t_quantile": "1c6e73b585cd03a3076e3af00b7716f01d29455fc6feb7fa7db9d75b3a4a2db7",
    "total": "976c2a2679b7ad4b21206e71ed987f93db4c9a4721864644e32cc09738fdc57a",
}
MODULES_AT_5CE30B6 = {
    "validation.py": "042907a6bbc907407966572c92a2000aa4bd5e3e4df86ed32ddf30606f26a9c6",
    "validation3.py": "3256b97c85b0d82f736ec481f3e26d5a070ab0bd1d15d9489d5eaef470f0e1c9",
}


def read(name):
    with open(tree_under_test.package_dir() / name, encoding="utf-8") as f:
        return f.read()


def definitions(source):
    """name -> (source text, syntax node) of every top-level definition or assignment."""
    out = {}
    for node in ast.parse(source).body:
        names = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        for n in names:
            out[n] = (ast.get_source_segment(source, node), node)
    return out


def used_by_the_studies(stats):
    """Every name of stats.py the two validation modules reach: used as `stats.<name>`, then everything those use."""
    need = {"t_interval"}
    for module in ("validation.py", "validation3.py"):
        for n in ast.walk(ast.parse(read(module))):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "stats":
                need.add(n.attr)
    todo, closure = sorted(need), set()
    while todo:
        name = todo.pop()
        if name in closure or name not in stats:
            continue
        closure.add(name)
        todo += [n.id for n in ast.walk(stats[name][1]) if isinstance(n, ast.Name) and n.id in stats and n.id not in closure]
    return closure


def test_every_definition_the_studies_use_is_listed():
    assert sorted(used_by_the_studies(definitions(read("stats.py")))) == sorted(AT_5CE30B6)


def test_no_listed_definition_has_changed_since_the_studies_ran():
    stats = definitions(read("stats.py"))
    changed = [name for name, digest in AT_5CE30B6.items()
               if name not in stats or hashlib.sha256(stats[name][0].encode()).hexdigest() != digest]
    assert changed == [], f"changed since the validation studies ran: {changed} - run the studies again"


def test_the_two_study_modules_are_those_that_ran():
    now = {m: hashlib.sha256(read(m).encode()).hexdigest() for m in MODULES_AT_5CE30B6}
    assert now == MODULES_AT_5CE30B6


def test_the_record_in_the_documentation_is_this_table():
    with open(tree_under_test.doc("validation", "validation-functions.md"), encoding="utf-8") as f:
        text = f.read()
    for name, digest in {**AT_5CE30B6, **{f"planspiel/{m}": d for m, d in MODULES_AT_5CE30B6.items()}}.items():
        assert f"| `{name}` | `{digest}` |" in text, name
