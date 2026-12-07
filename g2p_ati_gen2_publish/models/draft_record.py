import logging
import uuid

from odoo import fields, models

_logger = logging.getLogger(__name__)

# Draft selection field -> registry attribute holding the same (upper-cased) code.
UPPER_CODE_FIELDS = {
    "has_national_id": "has_national_id",
    "has_personal_phone": "has_personal_phone",
    "hh_is_household_head": "hh_is_household_head",
    "education": "education_level_ati",
    "martial_status": "marital_status_ati",
    "other_farmer_in_hh": "other_farmer_in_hh",
    "other_family_member_own_land": "other_family_member_own_land",
    "is_farmer": "is_farmer",
    "farming_type": "farming_type",
    "is_disabled": "is_disabled",
    "is_member_of_primary_cooperative": "is_member_of_primary_cooperative",
    "is_member_of_cooperative_union": "is_member_of_cooperative_union",
    "is_member_in_farmer_cluster": "is_member_in_farmer_cluster",
    "role_in_farmer_cluster": "role_in_farmer_cluster",
    "access_to_machinery": "access_to_machinery",
    "irrigation_types": "irrigation_type",
    "do_you_use_fertilizer": "do_you_use_fertilizer",
    "do_you_use_pesticide": "do_you_use_pesticide",
    "do_you_use_insecticide": "do_you_use_insecticide",
    "do_you_use_improved_seed": "do_you_use_improved_seed",
    "has_finance_access": "has_finance_access",
    "land_ownership": "land_ownership_summary",
}
PLAIN_FIELDS = {
    "first_name_amh": "first_name_amh",
    "family_name_amh": "family_name_amh",
    "gf_name_amh": "gf_name_amh",
    "first_name_other": "first_name_other",
    "family_name_other": "family_name_other",
    "gf_name_other": "gf_name_other",
    "birthdate_ec": "birthdate_ec",
    "age": "age",
    "is_psnp_user": "is_psnp_user",
    "father_included": "father_included",
    "mother_included": "mother_included",
    "size_of_family": "size_of_family",
    "number_of_children_in_family": "number_of_children_in_family",
    "number_of_males_in_family": "number_of_males_in_family",
    "number_of_females_in_family": "number_of_females_in_family",
    "amount_fertilizer_utilized": "amount_fertilizer_utilized",
    "amount_pesticide_utilized": "amount_pesticide_utilized",
    "amount_insecticide_utilized": "amount_insecticide_utilized",
    "amount_improved_seed_utilized": "amount_improved_seed_utilized",
    "total_land_area": "total_land_area",
    "total_land_owned_area": "total_land_owned_area",
    "total_land_rent_area": "total_land_rent_area",
    "total_land_crop_sharing_area": "total_land_crop_sharing_area",
}
CODE_FIELDS = {
    "primary_language_id": "primary_language_code",
    "primary_cooperative_id": "primary_cooperative_code",
    "cooperative_union_id": "cooperative_union_code",
    "primary_commodity_id": "primary_commodity_code",
}
CODE_LIST_FIELDS = {
    "machinery_type_ids": "machinery_type_codes",
    "crop_water_source_ids": "crop_water_source_codes",
    "livestock_water_source_ids": "livestock_water_source_codes",
    "finance_access_ids": "finance_access_codes",
    "hh_income_type_ids": "hh_income_type_codes",
}


def _upper(value):
    return value.upper() if value else None


def _code(record):
    if not record:
        return None
    return record.code or record.name


def _date(value):
    return fields.Date.to_string(value) if value else None


class G2PDraftRecord(models.Model):
    _inherit = "draft.record"

    gen2_publish_log_ids = fields.One2many("g2p.gen2.publish.log", "draft_record_id", string="Registry Deliveries")

    def action_submit(self):
        res = super().action_submit()
        self._gen2_send_on("submit")
        return res

    def action_publish(self):
        res = super().action_publish()
        self._gen2_send_on("publish")
        return res

    def _gen2_send_on(self, event):
        Log = self.env["g2p.gen2.publish.log"]
        if Log._is_enabled() and Log._send_on() == event:
            for draft in self:
                Log._enqueue(draft)

    # ------------------------------------------------------------ DCI mapping
    def _gen2_additional_attributes(self):
        attrs = {}
        for field_name, attr in UPPER_CODE_FIELDS.items():
            attrs[attr] = _upper(self[field_name])
        for field_name, attr in PLAIN_FIELDS.items():
            value = self[field_name]
            # Odoo returns False for empty non-boolean fields; the registry wants null.
            if self._fields[field_name].type == "boolean":
                attrs[attr] = bool(value)
            else:
                attrs[attr] = value if value not in (False, "") else None
        for field_name, attr in CODE_FIELDS.items():
            attrs[attr] = _code(self[field_name])
        for field_name, attr in CODE_LIST_FIELDS.items():
            records = self[field_name]
            attrs[attr] = [_code(r) for r in records] if records else None

        national_id = self.reg_ids[:1]
        value = national_id.value or ""
        attrs["national_id_masked"] = ("*" * max(len(value) - 4, 0)) + value[-4:] if value else None
        attrs["farmer_display_id"] = None
        attrs["latitude"] = self.latitude or None
        attrs["longitude"] = self.longitude or None
        # Kept in the raw ingest payload for traceability; the registry stores
        # location as a master-data geo id.
        for loc in ("region", "zone", "woreda", "kebele"):
            attrs[f"{loc}_name"] = self[f"{loc}_id"].name or None
        attrs["odoo_draft_id"] = self.id
        return attrs

    def _gen2_farm_details(self):
        farms = [
            {
                "place": {"name": land.land_id or "Land"},
                "land": {
                    "land_id": land.land_id or None,
                    "area": land.total_land_area or None,
                    "ownership_type": _upper(land.ownership_type),
                    "kebele_code": _code(land.land_kebele_id),
                    "certificate_provided": bool(land.certficate_provided),
                    "remark": land.remark or None,
                },
                "farming_activities": [],
            }
            for land in self.land_information_ids
        ]
        crops = [
            {
                "crop_code": _code(c.crop_id),
                "crop": c.crop_id.name or None,
                "planted_date": _date(c.collected_gc),
                "planted_date_ec": c.collected_ec or None,
                "season_code": _code(c.season_id),
                "is_diseased": _upper(c.is_diseased),
                "illness_type_codes": [_code(i) for i in c.illness_type_ids] or None,
            }
            for c in self.crop_information_ids
        ]
        animals = [
            {
                "type_code": _code(lv.livestock_type_id),
                "type": lv.livestock_type_id.name or None,
                "count": lv.number_of_livestock or None,
                "collected_date": _date(lv.collected_gc),
                "collected_date_ec": lv.collected_ec or None,
                "season_code": _code(lv.season_id),
                "is_diseased": _upper(lv.is_diseased),
                "illness_type_codes": [_code(i) for i in lv.illness_type_ids] or None,
            }
            for lv in self.livestock_information_ids
        ]
        if crops or animals:
            # In the registry Crop and Livestock rows are children of a Land; with 0 or 2+
            # lands it cannot pick the parent itself. Drafts do not link crops/livestock to
            # a land, so attach them to the first land, or to a placeholder land if none.
            if not farms:
                farms.append(
                    {
                        "place": {"name": "Farm"},
                        "land": {"remark": "Unspecified land (crops/livestock recorded without a land)"},
                        "farming_activities": [],
                    }
                )
            farms[0]["farming_activities"].append({"crop_production": crops, "animal_production": animals})
        # Explicit registry record ids so child rows can reference their land.
        for farm in farms:
            farm["land"]["record_id"] = str(uuid.uuid4())
        parent_id = farms[0]["land"]["record_id"] if farms else None
        for row in crops + animals:
            row["land_record_id"] = parent_id
        return farms

    def _gen2_build_dci_record(self):
        """Map this farmer draft to one DCI reg_record (see dci_to_ati_farmer.json.j2 in ati-extension)."""
        self.ensure_one()
        phones = [
            {"phone_number": p.phone_no, "phone_type": p.phone_type or None}
            for p in self.phone_number_ids
            if p.phone_no
        ]
        return {
            "registration_date": _date(fields.Date.context_today(self)),
            "famer_personal_details": {
                "demographic_info": {
                    "name": {
                        "first_name": self.given_name or None,
                        # Ethiopian naming: middle = father's name, last = grandfather's name
                        "middle_name": self.family_name or None,
                        "last_name": self.gf_name_eng or None,
                    },
                    "gender": _upper(self.gender),
                    "date_of_birth": _date(self.birthdate),
                    "identifier": {"identifier_type": "FARMER_ID", "identifier_value": None},
                },
                "phone_numbers": phones or None,
            },
            "farm_details": self._gen2_farm_details(),
            "additional_attributes": self._gen2_additional_attributes(),
        }
