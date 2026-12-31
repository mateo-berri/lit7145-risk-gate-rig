package litellm

import "testing"

func TestProbeStatusOK(t *testing.T) {
	if got := probeStatus("key"); got != 200 {
		t.Errorf("probeStatus(key) = %d, want 200", got)
	}
}

func TestProbeStatusEmptyKey(t *testing.T) {
	if got := probeStatus(""); got != 401 {
		t.Errorf("probeStatus(empty) = %d, want 401", got)
	}
}
