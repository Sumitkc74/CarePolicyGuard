// Synthetic sample batch rosters + procedure descriptions extracted from
// app.js (loaded before app.js; both defer, so document order is preserved).
// Practice data only: fictional patients for the synthetic demo. No DOM,
// network, or app state here. The roster literal is kept verbatim at column 0
// so template-literal note text (signature lines) is byte-identical.
(function (global) {
    "use strict";

    function getProcedureDescription(cptCode) {
        const codeMap = {
            '33249': 'ICD Implantation (Transvenous)',
            '33206': 'Pacemaker Insertion (Single Chamber)',
            '33207': 'Pacemaker Insertion (Transvenous)',
            '33208': 'Pacemaker Insertion (Dual Chamber)',
            'E0601': 'Continuous Airway Pressure (CPAP)',
            'E0470': 'Bi-Level Respiratory Assist (BiPAP)',
            'E1390': 'Home Oxygen Concentrator',
            'G0277': 'Hyperbaric Oxygen Therapy (HBOT)',
            '99214': 'Outpatient Clinic Evaluation (Level 4)',
            '99215': 'Outpatient Clinic Evaluation (Level 5)'
        };
        return codeMap[cptCode] || 'Medical Procedure';
    }

const SAMPLE_BATCH_ROSTERS = {
    practice: [
        {
            patient_id: "PT-CARD-881",
            patient_name: "Not on file",
            demographics: "68yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `68-year-old male with ischemic cardiomyopathy. Prior MI in 2021 (>3 years ago). Echo on 01/10/2024 shows severe systolic dysfunction with LVEF 28%. NYHA Class II symptoms with mild dyspnea on exertion. On guideline-directed medical therapy for >6 months with Carvedilol 25mg BID, Lisinopril 20mg daily, and Spironolactone 25mg daily. No cardiogenic shock, no terminal illness.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-PULM-701",
            patient_name: "Harold Finch",
            demographics: "52yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `52-year-old male with chronic severe snoring and witnessed apneas. Prior in-person face-to-face evaluation by Dr. Stevens documented severe daytime somnolence (Epworth 16/24). Diagnostic polysomnography performed showing severe OSA with AHI 36.4 events/hr. Recommending auto-CPAP trial.

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-WOUND-702",
            patient_name: "Arthur Pendelton",
            demographics: "64yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `64-year-old male with type 2 diabetes presenting with non-healing right plantar ulcer. Physical exam demonstrates Wagner Grade 3 diabetic foot ulcer with exposed tendon and deep abscess. Patient has undergone 45 days of standard wound care including sharp debridement and offloading without improvement. Lower extremity arterial Doppler demonstrates ABI 0.82 and palpable posterior tibial pulse.

Attending Physician: Dr. Evelyn Reed, MD
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-CARD-882",
            patient_name: "Beatrice Cox",
            demographics: "55yo F",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `55-year-old female post acute STEMI 12 days ago. Underwent emergency stenting. Echo demonstrates LVEF 30%. NYHA Class II. Currently in hospital recovering from acute event.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-PULM-703",
            patient_name: "Maria Santos",
            demographics: "70yo F",
            procedure_name: "Stationary Oxygen Concentrator",
            policy_id: "NCD-240.2",
            requested_procedure_code: "E1390",
            clinical_narrative: `70-year-old female with severe end-stage COPD. Resting arterial blood gas on room air demonstrates PaO2 51 mmHg and pulse oximetry SpO2 86% at rest. Prescribing home stationary oxygen concentrator continuous 2 L/min.

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-CARD-884",
            patient_name: "David Kim",
            demographics: "61yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `61-year-old male presenting with shortness of breath and lower extremity edema. Chart mentions heart failure with reduced ejection fraction, but recent quantitative echocardiogram or radionuclide LVEF measurement report is completely missing from current hospitalization records.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        }
    ],
    cardiology: [
        {
            patient_id: "PT-CARD-881",
            patient_name: "Not on file",
            demographics: "68yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `68-year-old male with ischemic cardiomyopathy. Prior MI in 2021 (>3 years ago). Echo on 01/10/2024 shows severe systolic dysfunction with LVEF 28%. NYHA Class II symptoms with mild dyspnea on exertion. On guideline-directed medical therapy for >6 months with Carvedilol 25mg BID, Lisinopril 20mg daily, and Spironolactone 25mg daily. No cardiogenic shock, no terminal illness.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-CARD-882",
            patient_name: "Beatrice Cox",
            demographics: "55yo F",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `55-year-old female post acute STEMI 12 days ago. Underwent emergency stenting. Echo demonstrates LVEF 30%. NYHA Class II. Currently in hospital recovering from acute event.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-CARD-883",
            patient_name: "Thomas Miller",
            demographics: "72yo F",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `72-year-old female with dilated non-ischemic cardiomyopathy. Transthoracic echocardiogram reveals LVEF 32%. Patient reports NYHA Class III heart failure symptoms with fatigue at low workloads. Treated with GDMT including Sacubitril/Valsartan 49/51mg and Metoprolol succinate 100mg for 5 months. No acute ischemic events. Life expectancy exceeds 1 year.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-CARD-884",
            patient_name: "David Kim",
            demographics: "61yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `61-year-old male presenting with shortness of breath and lower extremity edema. Chart mentions heart failure with reduced ejection fraction, but recent quantitative echocardiogram or radionuclide LVEF measurement report is completely missing from current hospitalization records.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        }
    ],
    pulmonology: [
        {
            patient_id: "PT-PULM-701",
            patient_name: "Harold Finch",
            demographics: "52yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `52-year-old male with chronic severe snoring and witnessed apneas. Prior in-person face-to-face evaluation by Dr. Stevens documented severe daytime somnolence (Epworth 16/24). Diagnostic polysomnography performed showing severe OSA with AHI 36.4 events/hr. Recommending auto-CPAP trial.

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-PULM-703",
            patient_name: "Maria Santos",
            demographics: "70yo F",
            procedure_name: "Stationary Oxygen Concentrator",
            policy_id: "NCD-240.2",
            requested_procedure_code: "E1390",
            clinical_narrative: `70-year-old female with severe end-stage COPD. Resting arterial blood gas on room air demonstrates PaO2 51 mmHg and pulse oximetry SpO2 86% at rest. Prescribing home stationary oxygen concentrator continuous 2 L/min.

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-PULM-704",
            patient_name: "Dennis Walker",
            demographics: "48yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `48-year-old male presenting with habitual snoring and morning sluggishness. Epworth Sleepiness Scale score is 11/24. No diagnostic overnight polysomnography or home sleep apnea test has been conducted to quantify apnea-hypopnea index (AHI).

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        }
    ],
    wound_care: [
        {
            patient_id: "PT-WOUND-702",
            patient_name: "Arthur Pendelton",
            demographics: "64yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `64-year-old male with type 2 diabetes presenting with non-healing right plantar ulcer. Physical exam demonstrates Wagner Grade 3 diabetic foot ulcer with exposed tendon and deep abscess. Patient has undergone 45 days of standard wound care including sharp debridement and offloading without improvement. Lower extremity arterial Doppler demonstrates ABI 0.82 and palpable posterior tibial pulse.

Attending Physician: Dr. Evelyn Reed, MD
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-WOUND-705",
            patient_name: "Clara Higgins",
            demographics: "58yo F",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `58-year-old female with type 2 diabetes with superficial Wagner Grade 1 neuropathic ulcer on lateral malleolus for 8 days. Conventional standard wound dressings applied for 1 week only. No osteomyelitis, deep abscess, or tendon involvement.

Attending Physician: Dr. Evelyn Reed, MD
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-WOUND-706",
            patient_name: "Franklin Scott",
            demographics: "71yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `71-year-old male with end-stage peripheral arterial disease and rapidly ascending wet gangrene with hemodynamic instability. Distal pulses absent. Non-compressible heavily calcified arteries with unrecordable ABI. Requires immediate surgical debridement and vascular intervention prior to any hyperbaric evaluation.

Attending Physician: Dr. Evelyn Reed, MD
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        }
    ],
    mixed: [
        {
            patient_id: "PT-CARD-881",
            patient_name: "Not on file",
            demographics: "68yo M",
            procedure_name: "ICD Implantation (Transvenous)",
            policy_id: "NCD-20.4",
            requested_procedure_code: "33249",
            clinical_narrative: `68-year-old male with ischemic cardiomyopathy. Prior MI in 2021 (>3 years ago). Echo on 01/10/2024 shows severe systolic dysfunction with LVEF 28%. NYHA Class II symptoms with mild dyspnea on exertion. On guideline-directed medical therapy for >6 months with Carvedilol 25mg BID, Lisinopril 20mg daily, and Spironolactone 25mg daily. No cardiogenic shock, no terminal illness.

Attending Physician: Dr. Marcus Vance, MD
Electronically signed by: /s/ Dr. Marcus Vance, MD`
        },
        {
            patient_id: "PT-PULM-701",
            patient_name: "Harold Finch",
            demographics: "52yo M",
            procedure_name: "Auto-Titrating CPAP Device",
            policy_id: "LCD-L33829",
            requested_procedure_code: "E0601",
            clinical_narrative: `52-year-old male with chronic severe snoring and witnessed apneas. Prior in-person face-to-face evaluation by Dr. Stevens documented severe daytime somnolence (Epworth 16/24). Diagnostic polysomnography performed showing severe OSA with AHI 36.4 events/hr. Recommending auto-CPAP trial.

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        },
        {
            patient_id: "PT-WOUND-702",
            patient_name: "Arthur Pendelton",
            demographics: "64yo M",
            procedure_name: "Hyperbaric Oxygen Therapy (HBOT)",
            policy_id: "NCD-20.29",
            requested_procedure_code: "G0277",
            clinical_narrative: `64-year-old male with type 2 diabetes presenting with non-healing right plantar ulcer. Physical exam demonstrates Wagner Grade 3 diabetic foot ulcer with exposed tendon and deep abscess. Patient has undergone 45 days of standard wound care including sharp debridement and offloading without improvement. Lower extremity arterial Doppler demonstrates ABI 0.82 and palpable posterior tibial pulse.

Attending Physician: Dr. Evelyn Reed, MD
Electronically signed by: /s/ Dr. Evelyn Reed, MD`
        },
        {
            patient_id: "PT-PULM-703",
            patient_name: "Maria Santos",
            demographics: "70yo F",
            procedure_name: "Stationary Oxygen Concentrator",
            policy_id: "NCD-240.2",
            requested_procedure_code: "E1390",
            clinical_narrative: `70-year-old female with severe end-stage COPD. Resting arterial blood gas on room air demonstrates PaO2 51 mmHg and pulse oximetry SpO2 86% at rest. Prescribing home stationary oxygen concentrator continuous 2 L/min.

Attending Physician: Dr. Robert Stevens, MD
Electronically signed by: /s/ Dr. Robert Stevens, MD`
        }
    ]
};

    const api = { SAMPLE_BATCH_ROSTERS, getProcedureDescription };
    global.CarePolicyGuardSampleRosters = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
