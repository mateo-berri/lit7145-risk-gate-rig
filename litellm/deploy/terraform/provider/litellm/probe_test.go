package litellm

import "testing"

func TestProbeStatusOK(t *testing.T) {
	if got := probeStatus("key"); got != 200 {
		t.Errorf("probeStatus(key) = %d, want 200", got)
	}
}
