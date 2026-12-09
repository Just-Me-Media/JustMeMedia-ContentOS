import Foundation
import Vision

let url = URL(fileURLWithPath: CommandLine.arguments[1])
let request = VNRecognizeTextRequest { request, _ in
    guard let observations = request.results as? [VNRecognizedTextObservation] else { return }
    for observation in observations {
        guard let candidate = observation.topCandidates(1).first else { continue }
        print(String(format: "%.2f\t%@", candidate.confidence, candidate.string))
    }
}
request.recognitionLevel = .fast
let handler = VNImageRequestHandler(url: url, options: [:])
try handler.perform([request])
