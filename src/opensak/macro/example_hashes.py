"""
src/opensak/macro/example_hashes.py — the example macros of past releases.

The db_access.source_hash() of every version of every example shipped up to
v1.24.0-beta.2. OpenSAK didn't record which version it had copied into the
user's macros folder then, so this is how examples.refresh_examples() knows
that such a copy is an old original and not the user's own edit (#1533).

Nothing to add here when an example changes: later copies are recorded when
they are made (examples.INSTALLED_KEY).
"""

from __future__ import annotations

PAST_EXAMPLE_HASHES: dict[str, frozenset[str]] = {
    "corrected_coords_form.lua": frozenset({
        "25f5f7cff40d880c365e04a48a4b4e1ab1503e96272d6a480e33d6dd0dc9727f",
        "4b1e0582d270eb25de5661b8386b34c63fff364c591b24b2283faa9ac561e326",
        "51ee89c4c676865f1b0f3eee2dc07e84762dcd514166371bd7ac66a4b3823a28",
        "61721d37d5e781bf65efddc130a8f3fe5d05d7f6bc46c22da423524961d83154",
    }),
    "corrected_coords_from_csv.lua": frozenset({
        "912c8b3b3d05e5b23c7bb1dcb5d4c5b7e6a92dd3839e39b211185ae9d8ac0ca7",
        "a846291b71d7d6037b2c1c7e85fd1e92c2d605f074343fee088463a866337639",
        "b0726d87dbc96308fbf73b660fcc02e8221b206f093e06061c35116662d5fbc9",
        "f8d3338e32d9703bf034313eb645903b94037f6c7fd90d8896692ca09edb614a",
    }),
    "database_statistics.lua": frozenset({
        "13ac5620901779c5dbed3f59c985c416f4a3af8debfa46f77bf7d08a59698065",
        "37399e4a725424d2da8ed601d7a89976f8cc6a7228f35cb2a92f6098944a31d1",
    }),
    "debugging_a_macro.lua": frozenset({
        "9c5be2f8924c1ac67233c11c13bfac0a7a5565d89a9f56743c88759efae34859",
    }),
    "delete_archived.lua": frozenset({
        "9b4989bbecdae121412794207cf752325c84503aeb0d37a7453afbfd84712470",
    }),
    "distance_bearing.lua": frozenset({
        "64583507749df3a38a3fbce032a94ea2c9f8593e860a9c9979702e6fd9e81ee0",
    }),
    "dnf_alert.lua": frozenset({
        "55ee654239a93d70586c03c5a1e17cb5a26b46d9f892f1b14be60c72c69b91f4",
    }),
    "dnf_stats.lua": frozenset({
        "4e499ccd9aaf74f24d6197d5f09d122ba41b906b66a6e7d003df89437bed5ed5",
        "92d3f69a04e50aaf39d3203e6eda9698b2edc3e8636ffaf0b8c23155c4df613d",
    }),
    "export_filters_to_gpx.lua": frozenset({
        "07faefb1c9bfd8fa8b924eaed297e3b298e52fcc2740323346cfae6ffd39e000",
        "118bee023112fe9372827fbc4a53a98baa1d39aca1e60ab0b4e175a08461156e",
        "2920d789527cedaec848753fa2a99b46a6d791f9d8a83288511b9136a9f02074",
        "e9c12723639f85aa5b5f26c69c6314b2e583ad1f2855e7c3ad297fe5ea4a9744",
    }),
    "export_with_form.lua": frozenset({
        "06a990bbb7c06cab2047fec3a932ab5b4259a2a18732f92bb54b3b07a0745e08",
        "78c9b6d5e45b3d79172ec2f6bf693c6e439db3056f5b9a4e450452a1f020680c",
        "8a44199e42a8a6c585c0de6e7bf2791081fa7daec171b72e0f6bca813c8267de",
        "902e89f1ed21e9910462d7cda1fa85e755c6a4bc2acbaa7824f6af177961e164",
    }),
    "find_statistics.lua": frozenset({
        "46df6b9fd2bb6ed9887f75740f95389b7c30c8179d6987935d850dd719dae796",
        "75b7b23cb87eadf8c8120cf764bae7474cf224027a2348017052cb6aa5fbb361",
    }),
    "find_with_form.lua": frozenset({
        "4a2c1cd20e7c492d806be89d8d68d0400b39772649fb79e3f82c9abb99d7a189",
        "6f216bf53a3754698c735be4d4dcf14a5e1202a107db1f721eecf23187ba00b1",
        "d62a6877e9fa5fd812158de7c623ab625870c9971eaa9b05a660d63ba6a6cd27",
        "edb12103d88fc116dafcd0df8eab3421f616bae30e1decf2d125739946b4b36d",
    }),
    "import_gsak_appdata.lua": frozenset({
        "0628635cb8c500c28d30fece1d7613a8e12533d7c8df624afd47b44b6480892b",
        "c37971a8fe8cff45ebd9c41e90624a7fc5b392b69148b7fddbae5a75d858adfc",
    }),
    "new_since_last_run.lua": frozenset({
        "2eaa132356f8f6dfe6752c4394d4ff78dbb263fa4175507568570ab1e2bf7c17",
        "5be505f020740c62df476648cb33a7601a7b976ca7155e398581e1159ce298e1",
        "63e7741de82cd0b130605e6b475ef372fc4ab6768c62df0ad8b71133fad131fd",
    }),
    "owned_statistics.lua": frozenset({
        "93db8505d2d06e18fac0aa1e426abd5400704b622f1983d1ef1cf7bbdd29a878",
        "a388eb798b18fb4c8d752e61d89de1ea9f6dacc048c3152b31cb5cfa86fa7aba",
        "c3776558d8e385655cf7cb595534088d23bbbc1308ca5f78057a11c77daf97bf",
    }),
    "puzzle_helper.lua": frozenset({
        "65f25fac216d70f11def9bd4649ad50646ab7f237b563cae2a51dc845d82b0c8",
        "9cad68bc20b72c830de3803aca5a1655597e7ed9dddfd5d0caa1ebc23346c4c0",
        "b75694aedaa2857db6faaffa71c1b3b25a748e083ffe946c222383916219a395",
    }),
    "quick_filter.lua": frozenset({
        "af7b16e4a3fd0bbc9c4ba64538d310df3e519a0a5c67c807a9b008b0d960c8f1",
    }),
    "refile_by_country.lua": frozenset({
        "7b0cd1c24f5392db815828bdc4708778ee83cff2185aa480b9e8947b4c0dea77",
        "900e04f5ee4613fcecfc6d07bd97e533ddf31569ca9b2f9e4e3c1298ec3a73db",
    }),
    "region_coverage.lua": frozenset({
        "8b85b3dd69b4462d5fcadb7bedb2187006782c9beaeebbb0f91f54155d9eb225",
        "9b6f0c8739cd41fee6b94373ca939dd6a11ff1474f1ab6f72052c3cea6bdba3b",
    }),
    "sql_report.lua": frozenset({
        "3f316f385d5e5553704a770368ee6678c62ed09aeb6c985c2f8b28585d8d1173",
        "9c594b2f3580e119fe24426d4e0124d0fd3e24ce554cb2133824b94609389385",
    }),
}
