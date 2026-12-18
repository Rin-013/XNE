// SPDX-License-Identifier: GPL-3.0-only
// Native macOS RAW development. Render from sensor data, never the RAF preview.
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers

func fail(_ reason: String) -> Never {
    FileHandle.standardError.write(Data(("XNE: " + reason + "\n").utf8))
    exit(1)
}

// Compress the brightest channel, scaling all three equally in linear P3.
// The curve joins the identity at the knee with slope 1 and approaches 1.
func rollOff(_ image: CIImage, context: CIContext) -> CIImage {
    guard let linear = CGColorSpace(name: CGColorSpace.extendedLinearDisplayP3) else {
        fail("Extended linear Display P3 is unavailable.")
    }
    let stride = Int(image.extent.width) * MemoryLayout<SIMD4<Float>>.stride
    var data = Data(count: stride * Int(image.extent.height))
    data.withUnsafeMutableBytes { buffer in
        context.render(image, toBitmap: buffer.baseAddress!, rowBytes: stride,
                       bounds: image.extent, format: .RGBAf, colorSpace: linear)
        let pixels = buffer.bindMemory(to: SIMD4<Float>.self)
        let knee: Float = 0.65
        for i in pixels.indices {
            let rgba = pixels[i]
            guard rgba.w == 1, rgba.x.isFinite, rgba.y.isFinite, rgba.z.isFinite else {
                fail("Invalid full-resolution RAW pixels. No file written.")
            }
            let peak = max(rgba.x, rgba.y, rgba.z)
            if peak > knee {
                let excess = peak - knee
                let mapped = knee + (1 - knee) * excess / (1 - knee + excess)
                var result = rgba * (mapped / peak)
                result.w = rgba.w
                pixels[i] = result
            }
        }
    }
    return CIImage(bitmapData: data, bytesPerRow: stride, size: image.extent.size,
                   format: .RGBAf, colorSpace: linear)
}

func develop(_ source: URL, _ destination: URL, ev: Float, highlights: Bool) throws {
    guard source.pathExtension.lowercased() == "raf",
          ["tif", "tiff"].contains(destination.pathExtension.lowercased()) else {
        fail("Choose an X-H1 RAF input and a new .tif or .tiff output.")
    }
    guard !FileManager.default.fileExists(atPath: destination.path) else {
        fail("Output already exists. Choose a new name.")
    }
    let handle = try FileHandle(forReadingFrom: source)
    let header = try handle.read(upToCount: 60)
    try handle.close()
    guard let header, header.count == 60, header.starts(with: "FUJIFILMCCD-RAW ".utf8),
          header[28..<60].prefix(while: { $0 != 0 && $0 != 32 }).elementsEqual("X-H1".utf8),
          let raw = CIRAWFilter(imageURL: source),
          raw.nativeSize == CGSize(width: 6000, height: 4000) else {
        fail("A full-size X-H1 RAW decode is unavailable on this Mac.")
    }
    raw.isDraftModeEnabled = false
    raw.exposure = ev
    if highlights { raw.extendedDynamicRangeAmount = 1 }
    let context = CIContext(options: [.workingFormat: CIFormat.RGBAf.rawValue])
    let expected = raw.orientation.rawValue >= 5 ? CGSize(width: 4000, height: 6000) : raw.nativeSize
    guard let decoded = raw.outputImage, decoded.extent.size == expected else {
        fail("Core Image could not decode a full-size RAF.")
    }
    let image = highlights ? rollOff(decoded, context: context) : decoded
    guard let space = CGColorSpace(name: CGColorSpace.displayP3),
          let pixels = context.createCGImage(image, from: image.extent, format: .RGBA16, colorSpace: space),
          pixels.bitsPerComponent == 16 else {
        fail("Core Image could not render full-resolution 16-bit RGB.")
    }

    // Start a new container from rendered pixels. Do not transfer source properties.
    let data = NSMutableData()
    guard let writer = CGImageDestinationCreateWithData(data, UTType.tiff.identifier as CFString, 1, nil) else {
        fail("Cannot create TIFF encoder.")
    }
    CGImageDestinationAddImage(writer, pixels, nil)
    guard CGImageDestinationFinalize(writer),
          let check = CGImageSourceCreateWithData(data, nil),
          let saved = CGImageSourceCreateImageAtIndex(check, 0, nil),
          saved.width == pixels.width, saved.height == pixels.height,
          saved.bitsPerComponent == 16, saved.colorSpace?.name == CGColorSpace.displayP3 else {
        fail("Cannot verify the 16-bit Display P3 TIFF. No file written.")
    }
    try (data as Data).write(to: destination, options: .withoutOverwriting)
    print("Saved \(saved.width) × \(saved.height) TIFF, 16 bits per channel, Display P3.")
}

var args = Array(CommandLine.arguments.dropFirst())
let highlights = args.last == "--highlights"
if highlights { args.removeLast() }
guard (2...3).contains(args.count), let ev = Float(args.count == 3 ? args[2] : "0"),
      ev.isFinite, (-5...5).contains(ev) else {
    fail("Usage: swift tools/develop.swift source.RAF new.tif [exposure EV from -5 to 5] [--highlights]")
}
do {
    try develop(URL(fileURLWithPath: args[0]), URL(fileURLWithPath: args[1]), ev: ev, highlights: highlights)
} catch {
    fail("Unable to read the RAF or create the new TIFF. Check file access and free space.")
}
