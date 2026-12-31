#!/usr/bin/env python3
"""Shelf membership: the right products on the right shelves.

Runs offline against the real shelves on disk (deals/<dept>/<shelf>/) and the
real rules in scripts/stamp-product-types.py and scripts/shelf_rules.py.

1. Nothing sits on a shelf in a department Amazon does not file it under.
   30 Dec: 36% of shelf slots were in the wrong department -- CeraVe body
   lotion under auto/body, dog bowls under baby/bowls. MJ's rule from the
   start: a shelf with the wrong stock on it is worse than a shelf that says
   it is empty.

2. "Laptops & Desktops" means laptops OR desktops. 31 Dec: an "A & B" shelf
   needed every word in one title, so no laptop ever matched, and the HP
   laptop fell back to Amazon's browse shelf -- Backup & File Management --
   and was linked there from the deal emails.

3. A part of an "A & B" name counts only when it is specific. "Office & PDF"
   must not take every laptop with "Office 365" in its title.
"""
import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("stamp", ROOT / "scripts" / "stamp-product-types.py")
stamp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stamp)
stamp.shelf_names.update(stamp.read_shelf_names())


def place(title, dept, sub=None, store="Amazon", pid="T1"):
    cat = [{"store": store, "external_id": pid, "category": dept, "subcategory": sub}]
    return stamp.shelf_membership(cat, {(store, pid): title}).get((store, pid), [])


class ShelfDepartment(unittest.TestCase):
    def test_body_lotion_is_not_auto(self):
        got = place("CeraVe Daily Moisturizing Body Lotion for Dry Skin", "beauty")
        self.assertFalse([s for s in got if s.startswith("auto/")], got)

    def test_dog_bowls_are_not_baby(self):
        got = place("Stainless Steel Dog Bowls Set of 2", "pets")
        self.assertFalse([s for s in got if s.startswith("baby/")], got)


class AmpersandShelves(unittest.TestCase):
    def test_laptop_reaches_laptops_and_desktops(self):
        got = place("HP 15.6 2027 N150 DDR5 Wi-Fi 6 1-Y Office 365 Laptop 128GB UFS", "computers",
                    "Backup & File Management")
        self.assertIn("computers/laptops-desktops", got)
        self.assertNotIn("computers/backup-file-management", got)

    def test_office_word_does_not_capture_laptops(self):
        got = place("Lenovo Business Laptop 2027, Office 365, 8GB DDR5", "computers")
        self.assertNotIn("computers/office-pdf", got)

    def test_backup_software_still_on_backup_shelf(self):
        got = place("Easy Backup 2025 | Backup without previous knowledge", "computers",
                    "Backup & File Management")
        self.assertIn("computers/backup-file-management", got)


class FeedShelves(unittest.TestCase):
    def test_feed_product_keeps_its_own_filing(self):
        got = place("Some projector", "electronics", "TVs & Home Theater", store="Geekbuying", pid="gb1")
        self.assertEqual(got, ["electronics/tvs-home-theater"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
