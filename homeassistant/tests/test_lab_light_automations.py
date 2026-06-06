import unittest
from pathlib import Path


HA_DIR = Path(__file__).resolve().parents[1]
CONFIGURATION_PATH = HA_DIR / "configuration.yaml"
AUTOMATIONS_PATH = HA_DIR / "automations.yaml"


def _automation_block(text: str, automation_id: str) -> str:
    marker = f"- id: {automation_id}"
    if marker not in text:
        raise AssertionError(f"missing automation id: {automation_id}")
    start = text.index(marker)
    next_start = text.find("\n- id:", start + len(marker))
    if next_start == -1:
        return text[start:]
    return text[start:next_start]


class LabLightAutomationTests(unittest.TestCase):
    def test_home_assistant_loads_automation_file_and_default_integrations(self):
        config = CONFIGURATION_PATH.read_text(encoding="utf-8")

        self.assertIn("default_config:", config)
        self.assertIn("automation: !include automations.yaml", config)

    def test_voice_light_automations_target_lab_light_switch(self):
        automations = AUTOMATIONS_PATH.read_text(encoding="utf-8")

        for automation_id, service in (
            ("voice_light_on", "switch.turn_on"),
            ("voice_light_off", "switch.turn_off"),
        ):
            block = _automation_block(automations, automation_id)
            self.assertIn(f"service: {service}", block)
            self.assertIn("entity_id: switch.lab_light", block)

    def test_friday_webhook_light_automations_target_lab_light_switch(self):
        automations = AUTOMATIONS_PATH.read_text(encoding="utf-8")

        for automation_id, webhook_id, service in (
            ("friday_light_on_webhook", "smartlab_light_on", "switch.turn_on"),
            ("friday_light_off_webhook", "smartlab_light_off", "switch.turn_off"),
        ):
            block = _automation_block(automations, automation_id)
            self.assertIn("platform: webhook", block)
            self.assertIn(f"webhook_id: {webhook_id}", block)
            self.assertIn(f"service: {service}", block)
            self.assertIn("entity_id: switch.lab_light", block)

    def test_scheduled_2200_light_off_targets_lab_light_switch(self):
        automations = AUTOMATIONS_PATH.read_text(encoding="utf-8")

        block = _automation_block(automations, "scheduled_lab_light_off_2200")

        self.assertIn("platform: time", block)
        self.assertIn('at: "22:00:00"', block)
        self.assertIn("service: switch.turn_off", block)
        self.assertIn("entity_id: switch.lab_light", block)

    def test_scheduled_0750_light_on_targets_lab_light_switch(self):
        automations = AUTOMATIONS_PATH.read_text(encoding="utf-8")

        block = _automation_block(automations, "scheduled_lab_light_on_0750")

        self.assertIn("platform: time", block)
        self.assertIn('at: "07:50:00"', block)
        self.assertIn("service: switch.turn_on", block)
        self.assertIn("entity_id: switch.lab_light", block)


if __name__ == "__main__":
    unittest.main()
