import re
TAXONOMY = {
 'battery_type': {'lithium_ion': r'\blithium[- ]ion\b|\bli[- ]ion\b|\blibs?\b', 'lithium_metal': r'\blithium[- ]metal\b', 'lead_acid': r'\blead[- ]acid\b', 'solid_state': r'\bsolid[- ]state\s+(?:batter(?:y|ies)|cells?)\b'},
 'failure_type': {'thermal_runaway': r'\bthermal runaway\b', 'short_circuit': r'\bshort[- ]circuit(?:s|ing)?\b', 'overcharge': r'\bovercharg(?:e|ing|ed)\b', 'overdischarge': r'\bover[- ]?discharg(?:e|ing|ed)\b', 'aging': r'\b(?:ag(?:e|ing|ed)|degradation|capacity fade)\b', 'fire': r'\b(?:fire|flame)\b'},
 'test_method': {'calorimetry': r'\bcalorimetr\w*\b', 'nail_penetration': r'\bnail penetration\b', 'abuse_test': r'\babuse test\w*\b', 'cycling': r'\b(?:battery|cell|electrochemical|charge[- /]discharge)\s+(?:cycle|cycling|cycles)\b|\bcycle life\b', 'simulation': r'\b(?:simulat\w*|model(?:ing|ling))\b'},
 'safety_measure': {'thermal_management': r'\bthermal management\b', 'battery_management': r'\bbattery management system\b|\bbms\b', 'fire_suppression': r'\bfire suppression\b', 'early_warning': r'\bearly warning\b'},
}
def classify(text):
    return {field: ';'.join(label for label, pattern in labels.items() if re.search(pattern, text, re.I)) or 'unknown' for field, labels in TAXONOMY.items()}
