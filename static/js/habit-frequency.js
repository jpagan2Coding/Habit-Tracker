// Show the extra frequency fields only for "Selected days" and "Every few days"
(function () {
    const frequency = document.getElementById('habit-frequency');
    const selectedDaysFields = document.getElementById('selected-days-fields');
    const intervalFields = document.getElementById('interval-fields');

    if (!frequency) return;

    function updateFrequencyFields() {
        if (selectedDaysFields) selectedDaysFields.hidden = frequency.value !== 'selected_days';
        if (intervalFields) intervalFields.hidden = frequency.value !== 'every_n_days';
    }

    frequency.addEventListener('change', updateFrequencyFields);
    updateFrequencyFields();
})();