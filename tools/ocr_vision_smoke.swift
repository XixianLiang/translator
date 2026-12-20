import AppKit
import Foundation
import Vision
import CoreML
import Darwin
import ImageIO

func peakRSSBytes() -> UInt64 {
    var usage = rusage()
    guard getrusage(RUSAGE_SELF, &usage) == 0 else { return 0 }
    return UInt64(usage.ru_maxrss)
}

func deviceName(_ device: MLComputeDevice) -> String {
    switch device {
    case .cpu: return "CPU"
    case .gpu: return "GPU"
    case .neuralEngine: return "Neural Engine (ANE)"
    @unknown default: return "unknown compute device"
    }
}

let arguments = Array(CommandLine.arguments.dropFirst())
let jsonOutput = arguments.contains("--json")
let positional = arguments.filter { !$0.hasPrefix("--") }
let imagePath = positional.first ?? "test.png"
let requestedDevice = positional.count > 1 ? positional[1].lowercased() : "auto"
let url = URL(fileURLWithPath: imagePath)
let maxImagePixels = 500_000_000
let maxImageEdge = 100_000
let processingMaxEdge = 4_096
guard let imageSource = CGImageSourceCreateWithURL(url as CFURL, nil),
      let properties = CGImageSourceCopyPropertiesAtIndex(imageSource, 0, nil) as? [CFString: Any],
      let rawWidth = (properties[kCGImagePropertyPixelWidth] as? NSNumber)?.intValue,
      let rawHeight = (properties[kCGImagePropertyPixelHeight] as? NSNumber)?.intValue else {
    fputs("Could not decode raster image at its pixel dimensions.\n", stderr)
    exit(2)
}
guard rawWidth > 0, rawHeight > 0, rawWidth <= maxImageEdge, rawHeight <= maxImageEdge,
      rawWidth <= maxImagePixels / rawHeight else {
    fputs("image_pixel_limit_exceeded: safety ceiling is \(maxImagePixels) source pixels and \(maxImageEdge) px per edge\n", stderr)
    exit(4)
}
// Normalize EXIF orientation once so Vision boxes, document-table cells, and
// the renderer all use the same top-left coordinate system. The generated
// thumbnail bounds OCR/inpaint memory for large camera photos.
let orientedOptions: [CFString: Any] = [
    kCGImageSourceCreateThumbnailFromImageAlways: true,
    kCGImageSourceCreateThumbnailWithTransform: true,
    kCGImageSourceThumbnailMaxPixelSize: processingMaxEdge
]
guard let cgImage = CGImageSourceCreateThumbnailAtIndex(imageSource, 0, orientedOptions as CFDictionary) else {
    fputs("Could not normalize image orientation.\n", stderr)
    exit(2)
}
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["ru-RU"]
request.usesLanguageCorrection = true

let supported = try request.supportedRecognitionLanguages()
if !jsonOutput {
    print("image=\(url.path)")
    print("requested_compute_device=\(requestedDevice)")
    print("vision_revision=\(request.revision)")
    print("ru-RU_supported=\(supported.contains("ru-RU"))")
    print("supported_languages=\(supported.joined(separator: ","))")
}
guard supported.contains("ru-RU") else {
    fputs("This Vision runtime does not support ru-RU at the selected recognition level.\n", stderr)
    exit(2)
}

do {
    let devices = try request.supportedComputeStageDevices
    for (stage, stageDevices) in devices {
        if !jsonOutput { print("compute_stage=\(stage.rawValue) supported_devices=\(stageDevices.map(deviceName).joined(separator: ","))") }
        if requestedDevice != "auto" {
            let selected = stageDevices.first { device in
                switch (requestedDevice, device) {
                case ("cpu", .cpu): return true
                case ("gpu", .gpu): return true
                case ("ane", .neuralEngine): return true
                default: return false
                }
            }
            guard let selected else {
                fputs("Requested device '\(requestedDevice)' is unsupported for stage \(stage.rawValue).\n", stderr)
                exit(3)
            }
            request.setComputeDevice(selected, for: stage)
            if !jsonOutput { print("assigned_compute_device=\(deviceName(selected)) stage=\(stage.rawValue)") }
        }
    }
} catch {
    if !jsonOutput { print("compute_devices=unavailable (\(error))") }
}

let start = DispatchTime.now().uptimeNanoseconds
let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
try handler.perform([request])
let normalizedData = NSMutableData()
guard let pngDestination = CGImageDestinationCreateWithData(normalizedData, "public.png" as CFString, 1, nil) else {
    fatalError("Could not create normalized OCR image data")
}
CGImageDestinationAddImage(pngDestination, cgImage, nil)
guard CGImageDestinationFinalize(pngDestination) else { fatalError("Could not encode normalized OCR image") }
let documentObservations = try await RecognizeDocumentsRequest().perform(on: normalizedData as Data)
let elapsed = Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000_000
let observations = request.results ?? []
if jsonOutput {
    let boxes: [[String: Any]] = observations.enumerated().map { index, observation in
        let box = observation.boundingBox
        let candidate = observation.topCandidates(1).first
        var textSpans: [[String: Any]] = []
        if let candidate {
            let text = candidate.string
            let tokenExpression = try! NSRegularExpression(pattern: #"\S+"#)
            for tokenMatch in tokenExpression.matches(in: text, range: NSRange(text.startIndex..., in: text)) {
                guard let tokenRange = Range(tokenMatch.range, in: text),
                      let tokenObservation = try? candidate.boundingBox(for: tokenRange) else { continue }
                let tokenBox = tokenObservation.boundingBox
                textSpans.append(["text": String(text[tokenRange]),
                                  "bbox": [tokenBox.origin.x, tokenBox.origin.y, tokenBox.width, tokenBox.height]])
            }
        }
        return ["index": index, "confidence": candidate?.confidence ?? 0,
                "text": candidate?.string ?? "",
                "bbox": [box.origin.x, box.origin.y, box.width, box.height],
                "text_spans": textSpans]
    }
    let tables: [[String: Any]] = documentObservations.flatMap { document in
        document.document.tables.map { table in
            ["confidence": document.confidence,
             "rows": table.rows.map { row in
                 row.map { cell in
                     let box = cell.content.boundingRegion.normalizedPath.boundingBox
                     return ["text": cell.content.text.transcript,
                             "bbox": [box.origin.x, box.origin.y, box.width, box.height]] as [String: Any]
                 }
             }] as [String: Any]
        }
    }
    let object: [String: Any] = ["image": url.path, "source_image_size": [rawWidth, rawHeight],
                                 "image_size": [cgImage.width, cgImage.height],
                                 "scale_factors": [Double(cgImage.width) / Double(rawWidth),
                                                   Double(cgImage.height) / Double(rawHeight)],
                                 "requested_compute_device": requestedDevice,
                                 "vision_revision": request.revision, "language": "ru-RU",
                                 "wall_time_seconds": elapsed, "peak_rss_bytes": peakRSSBytes(),
                                 "boxes": boxes, "document_tables": tables]
    let data = try JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
    print(String(data: data, encoding: .utf8)!)
} else {
    print(String(format: "wall_time_seconds=%.3f", elapsed))
    print("peak_rss_bytes=\(peakRSSBytes())")
    print("line_count=\(observations.count)")
}
for (index, observation) in (jsonOutput ? [] : observations).enumerated() {
    let box = observation.boundingBox
    let candidate = observation.topCandidates(1).first
    let text = candidate?.string ?? ""
    let confidence = candidate?.confidence ?? 0
    print(String(format: "%03d confidence=%.4f bbox=(x:%.6f,y:%.6f,w:%.6f,h:%.6f) text=%@",
                 index + 1, confidence, box.origin.x, box.origin.y, box.width, box.height,
                 String(reflecting: text)))
}
