"""
The one-time migration of a workspace app_config.json (#674): the retired override flag's line
goes, and the rest of the file stays as it was written.
"""

import pytest

from python.experiments.retire_warn_on_parameter_override import without_flag

_WORKSPACE = '''{
  "console_logging": {
    "log_level": "INFO",
    "warn_on_parameter_override": false,
    "enabled": true
  },
  "backtesting": {"execution": {"parallel_workers": 4}}
}
'''


class TestTheFlagIsRetiredFromAWorkspace:

    def test_only_the_flags_line_goes(self):
        migrated = without_flag(_WORKSPACE)

        assert migrated == _WORKSPACE.replace('    "warn_on_parameter_override": false,\n', '')

    def test_a_flag_on_the_last_line_of_its_section_takes_the_comma_before_it(self):
        text = '{\n  "console_logging": {\n    "enabled": true,\n    "warn_on_parameter_override": true\n  }\n}\n'

        assert without_flag(text) == '{\n  "console_logging": {\n    "enabled": true\n  }\n}\n'

    def test_a_flag_not_on_a_line_of_its_own_is_left_to_the_operator(self):
        with pytest.raises(ValueError, match='remove it by hand'):
            without_flag('{"console_logging": {"warn_on_parameter_override": true, "enabled": true}}')

    def test_a_file_without_the_flag_is_left_alone(self):
        assert without_flag('{"console_logging": {"enabled": true}}') is None
