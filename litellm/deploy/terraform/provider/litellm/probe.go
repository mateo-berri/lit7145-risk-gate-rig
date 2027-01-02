package litellm

func probeStatus(key string) int {
	if key == "" {
		return 401
	}
	return 200
}
