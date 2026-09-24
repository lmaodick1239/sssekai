import unittest
from typing import Optional, List, Mapping, Dict
from sssekai.abcache import fromdict, SekaiSystemData, SekaiAppVersion, AbCacheEntry, AbCacheIndex


class TestFromDict(unittest.TestCase):
    def test_optional_list_dataclass(self):
        d = [{
            "systemProfile": "production",
            "appVersion": "6.8.1",
            "multiPlayVersion": "1",
            "appVersionStatus": "status",
            "assetVersion": "6.8.1.0",
        }]
        res = fromdict(Optional[List[SekaiAppVersion]], d)
        self.assertIsInstance(res, list)
        self.assertEqual(len(res), 1)
        self.assertIsInstance(res[0], SekaiAppVersion)
        self.assertEqual(res[0].appVersion, "6.8.1")

    def test_sekai_system_data(self):
        data = {
            "serverDate": 1720000000,
            "timezone": "Asia/Tokyo",
            "profile": "production",
            "maintenanceStatus": "out_of_service",
            "appVersions": [
                {
                    "systemProfile": "production",
                    "appVersion": "6.8.1",
                    "multiPlayVersion": "1",
                    "appVersionStatus": "status",
                    "assetVersion": "6.8.1.0",
                }
            ],
        }
        res = fromdict(SekaiSystemData, data)
        self.assertIsInstance(res, SekaiSystemData)
        self.assertIsNotNone(res.appVersions)
        self.assertEqual(len(res.appVersions), 1)
        self.assertIsInstance(res.appVersions[0], SekaiAppVersion)
        self.assertEqual(res.appVersions[0].appVersion, "6.8.1")

    def test_optional_primitives_and_mappings(self):
        self.assertEqual(fromdict(Optional[str], "hello"), "hello")
        self.assertIsNone(fromdict(Optional[str], None))
        self.assertEqual(fromdict(Optional[dict], {"a": 1}), {"a": 1})
        self.assertIsNone(fromdict(Optional[dict], None))
        self.assertEqual(fromdict(Optional[List[str]], ["a", "b"]), ["a", "b"])
        self.assertIsNone(fromdict(Optional[List[str]], None))


if __name__ == "__main__":
    unittest.main()
