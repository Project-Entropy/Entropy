from google_adaptor import google_ai
from nvidia_adaptor import nvidia_ai
from meta_adaptor import meta_ai

ADAPTORS = {
    "google": google_ai,
    "nvidia": nvidia_ai,
    "meta": meta_ai
}