import AppKit
import Foundation
import ImageIO
import CoreText

struct PaintItem: Decodable {
    let row: Int
    let erase_bboxes: [[Double]]
    let paint_bbox: [Double]
    let text: String
}

struct PreparedItem {
    let item: PaintItem
    let rect: NSRect
    let frameSetter: CTFramesetter
    let usedHeight: CGFloat
}

func clamp(_ value: Int, _ lower: Int, _ upper: Int) -> Int { max(lower, min(upper, value)) }

guard CommandLine.arguments.count == 4 else {
    fputs("Usage: swift render_translated_image.swift input-image paint-spec.json output.png\n", stderr)
    exit(2)
}
let inputURL = URL(fileURLWithPath: CommandLine.arguments[1])
let specURL = URL(fileURLWithPath: CommandLine.arguments[2])
let outputURL = URL(fileURLWithPath: CommandLine.arguments[3])
let items = try JSONDecoder().decode([PaintItem].self, from: Data(contentsOf: specURL))
let maxImagePixels = 500_000_000
let maxImageEdge = 100_000
let processingMaxEdge = 4_096
guard let imageSource = CGImageSourceCreateWithURL(inputURL as CFURL, nil),
      let properties = CGImageSourceCopyPropertiesAtIndex(imageSource, 0, nil) as? [CFString: Any],
      let rawWidth = (properties[kCGImagePropertyPixelWidth] as? NSNumber)?.intValue,
      let rawHeight = (properties[kCGImagePropertyPixelHeight] as? NSNumber)?.intValue else {
    fatalError("Unable to decode source image")
}
guard rawWidth > 0, rawHeight > 0, rawWidth <= maxImageEdge, rawHeight <= maxImageEdge,
      rawWidth <= maxImagePixels / rawHeight else {
    fputs("image_pixel_limit_exceeded: safety ceiling is \(maxImagePixels) source pixels and \(maxImageEdge) px per edge\n", stderr)
    exit(4)
}
let orientedOptions: [CFString: Any] = [
    kCGImageSourceCreateThumbnailFromImageAlways: true,
    kCGImageSourceCreateThumbnailWithTransform: true,
    kCGImageSourceThumbnailMaxPixelSize: processingMaxEdge
]
guard let cgImage = CGImageSourceCreateThumbnailAtIndex(imageSource, 0, orientedOptions as CFDictionary) else {
    fatalError("Unable to normalize source image orientation")
}
let image = NSImage(cgImage: cgImage, size: NSSize(width: cgImage.width, height: cgImage.height))
guard
      let source = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: cgImage.width, pixelsHigh: cgImage.height,
                                    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                    colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0) else {
    fatalError("Unable to decode source image")
}
let width = source.pixelsWide, height = source.pixelsHigh
let bitmapContext = NSGraphicsContext(bitmapImageRep: source)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = bitmapContext
bitmapContext.imageInterpolation = .high
image.draw(in: NSRect(x: 0, y: 0, width: width, height: height))
bitmapContext.flushGraphics()
NSGraphicsContext.restoreGraphicsState()

NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = bitmapContext
var prepared: [PreparedItem] = []
var unrendered: [Int] = []
for item in items {
    guard item.paint_bbox.count == 4 else { continue }
    let rect = NSRect(x: item.paint_bbox[0] * Double(width), y: item.paint_bbox[1] * Double(height),
                      width: item.paint_bbox[2] * Double(width), height: item.paint_bbox[3] * Double(height))
    var fontSize = min(38.0, max(16.0, rect.height * 0.58))
    var setter: CTFramesetter? = nil
    var usedHeight: CGFloat = 0
    var fits = false
    while fontSize >= 10 {
        let font = CTFontCreateWithName("PingFangSC-Regular" as CFString, fontSize, nil)
        let attrs: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: CGColor(gray: 0.12, alpha: 1)]
        let attributed = NSAttributedString(string: item.text, attributes: attrs)
        let candidate = CTFramesetterCreateWithAttributedString(attributed)
        var fitRange = CFRange()
        let size = CTFramesetterSuggestFrameSizeWithConstraints(candidate, CFRange(location: 0, length: attributed.length), nil,
                                                                  CGSize(width: max(1, rect.width - 8), height: max(1, rect.height - 4)), &fitRange)
        if fitRange.length == attributed.length && size.height <= rect.height - 4 && size.width <= rect.width - 4 {
            setter = candidate; usedHeight = size.height; fits = true; break
        }
        fontSize -= 1
    }
    if !fits { unrendered.append(item.row); continue }
    prepared.append(PreparedItem(item: item, rect: rect, frameSetter: setter!, usedHeight: usedHeight))
}
for entry in prepared {
    let item = entry.item
    let rect = entry.rect
    for box in item.erase_bboxes where box.count == 4 {
        let eraseRect = NSRect(x: box[0] * Double(width), y: box[1] * Double(height),
                               width: box[2] * Double(width), height: box[3] * Double(height))
        let leftX = clamp(Int(eraseRect.minX) - 10, 0, width - 1)
        func sample(_ x: Int, _ y: Int) -> NSColor {
            (source.colorAt(x: clamp(x, 0, width - 1), y: clamp(y, 0, height - 1)) ?? NSColor(calibratedWhite: 0.88, alpha: 1))
                .usingColorSpace(.deviceRGB) ?? NSColor(calibratedWhite: 0.88, alpha: 1)
        }
        let sampleXs = [leftX, clamp(Int(eraseRect.minX) - 6, 0, width - 1), clamp(Int(eraseRect.minX) - 3, 0, width - 1)]
        let sampleYs = [Int(eraseRect.minY) + 2, Int(eraseRect.midY), Int(eraseRect.maxY) - 2]
        let colors = sampleXs.flatMap { x in sampleYs.map { y in sample(x, y) } }
        func median(_ values: [CGFloat]) -> CGFloat { values.sorted()[values.count / 2] }
        let paper = NSColor(calibratedRed: median(colors.map(\.redComponent)),
                            green: median(colors.map(\.greenComponent)),
                            blue: median(colors.map(\.blueComponent)), alpha: 1)
        // Median local paper sampling avoids the obvious gray blocks made by a
        // fixed paint color while avoiding contamination from neighboring glyphs.
        paper.setFill()
        NSBezierPath(rect: eraseRect).fill()
    }
    let textRect = NSRect(x: rect.minX + 4,
                          y: rect.minY + max(2, (rect.height - entry.usedHeight) / 2),
                          width: rect.width - 8, height: entry.usedHeight + 2)
    let path = CGMutablePath(); path.addRect(textRect)
    let frame = CTFramesetterCreateFrame(entry.frameSetter, CFRange(location: 0, length: 0), path, nil)
    let context = bitmapContext.cgContext
    context.saveGState()
    context.textMatrix = .identity
    CTFrameDraw(frame, context)
    context.restoreGState()
}
bitmapContext.flushGraphics()
NSGraphicsContext.restoreGraphicsState()
guard let png = source.representation(using: .png, properties: [:]) else { fatalError("PNG encoding failed") }
try png.write(to: outputURL, options: .atomic)
let result: [String: Any] = ["rendered_rows": prepared.map { $0.item.row }, "unrendered_rows": unrendered,
                             "image_size": [width, height], "source_image_size": [rawWidth, rawHeight],
                             "scale_factors": [Double(width) / Double(rawWidth), Double(height) / Double(rawHeight)]]
let statusData = try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
print(String(data: statusData, encoding: .utf8)!)
