import CryptoKit
import Foundation
import Metal
import simd
import zlib

/// A local presentation choice, independent of the exercise and its authored muscle roles.
public enum ExerciseBodyShape: String, CaseIterable, Identifiable, Sendable {
  case narrow, standard, broad
  public var id: Self { self }

  public var title: String {
    switch self {
    case .narrow: "Narrow"
    case .standard: "Standard"
    case .broad: "Broad"
    }
  }

  var coefficient: Float {
    switch self {
    case .narrow: -1.5
    case .standard: 0
    case .broad: 1.5
    }
  }
}

/// V5 is an optional layer over an exact detailed mesh. A compact installation,
/// unrecognized archive, or edited clip remains usable with the original buffer.
struct BodySurface {
  private struct Manifest: Decodable {
    let format, vertexCount, indexCount, slotCount: Int
    let vertexSHA256, indexSHA256, dataSHA256: String
    let ranges: [[Int]]
    let keys: [String: Int]
  }

  private let manifest: Manifest
  private let archive: Data
  private let slots: [Int]
  private let mode: [SIMD3<Float>]

  init?(root: URL, model: ModelData, vertices: Data, indices: Data) {
    func digest(_ data: Data) -> String {
      SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }
    guard model.correctiveFormat == 1,
      let metadata = try? Data(contentsOf: root.appendingPathComponent("surface.json")),
      let info = try? JSONDecoder().decode(Manifest.self, from: metadata),
      info.format == 1, info.vertexCount == model.vertexCount, info.indexCount == model.indexCount,
      (1...65535).contains(info.slotCount), !info.ranges.isEmpty,
      info.keys.values.allSatisfy({ info.ranges.indices.contains($0) }),
      let data = try? Data(contentsOf: root.appendingPathComponent("surface.bin"), options: .mappedIfSafe),
      digest(vertices) == info.vertexSHA256, digest(indices) == info.indexSHA256,
      digest(data) == info.dataSHA256
    else { return nil }
    var end = info.vertexCount * 2 + info.slotCount * 6
    for pair in info.ranges {
      guard pair.count == 2, pair[0] == end, pair[1] > 0, pair[1] <= data.count - end
      else { return nil }
      end += pair[1]
    }
    guard end == data.count else { return nil }
    let mapping = data.withUnsafeBytes { bytes in
      (0..<info.vertexCount).map { Int(bytes.loadUnaligned(fromByteOffset: 2 * $0, as: UInt16.self)) }
    }
    guard mapping.allSatisfy({ $0 <= info.slotCount }) else { return nil }
    slots = mapping
    manifest = info
    archive = data
    mode = data.withUnsafeBytes { bytes in
      func component(_ i: Int) -> Float {
        Float(bytes.loadUnaligned(fromByteOffset: i, as: Int16.self))
      }
      // Slot zero is fixed. Material copies of one position have the same slot.
      var result = [SIMD3<Float>.zero]
      for i in 0..<info.slotCount {
        let p = info.vertexCount * 2 + 6 * i
        result.append(SIMD3(component(p), component(p+2), component(p+4)))
      }
      return result
    }
  }

  func contains(_ key: String?) -> Bool {
    guard let key else { return false }
    return manifest.keys[key] != nil
  }

  private func offsets(_ key: String, _ shape: ExerciseBodyShape) throws -> [SIMD3<Float>] {
    guard let index = manifest.keys[key] else {
      throw ExerciseDummyError.invalidAsset("Missing contact mask for this motion.")
    }
    let pair = manifest.ranges[index]
    var gain = [UInt16](repeating: 0, count: manifest.slotCount + 1)
    var size = uLong(manifest.slotCount * 2)
    let status = gain.withUnsafeMutableBytes { output in
      archive.withUnsafeBytes { input in
        uncompress(output.bindMemory(to: UInt8.self).baseAddress! + 2, &size,
                   input.bindMemory(to: UInt8.self).baseAddress! + pair[0], uLong(pair[1]))
      }
    }
    guard status == Z_OK, size == manifest.slotCount * 2 else {
      throw ExerciseDummyError.invalidAsset("Invalid surface contact data.")
    }
    return gain.indices.map { i in
      mode[i] * (Float(Double(gain[i]) * Double(shape.coefficient) * 1e-6 / 65535))
    }
  }

  /// Allocate only when changing exercise or shape. In-flight draws retain
  /// their own buffer. The V4 bind and corrective bytes are never modified.
  func mesh(from original: GPUMesh, key: String, shape: ExerciseBodyShape) throws -> GPUMesh {
    let delta = try offsets(key, shape)
    let base = original.vertices.contents()
    guard let buffer = original.vertices.device.makeBuffer(
      bytes: base, length: slots.count * 40, options: .storageModeShared)
    else { throw ExerciseDummyError.rendering("Shape buffer allocation failed.") }
    let bind = buffer.contents()
    func position(_ bytes: UnsafeRawPointer, _ i: Int) -> SIMD3<Float> {
      bytes.load(fromByteOffset: i * 40, as: SIMD3Packed.self).vector
    }
    for i in slots.indices where slots[i] != 0 {
      let p = position(base, i) + delta[slots[i]]
      bind.storeBytes(of: SIMD3Packed(p), toByteOffset: i * 40, as: SIMD3Packed.self)
    }

    // Apply only the change of area-weighted normal. This preserves the
    // authored shading and V4 normal corrections, including at material seams.
    var before = Array(repeating: SIMD3<Float>.zero, count: mode.count)
    var after = before
    let indices = original.indices.contents().assumingMemoryBound(to: UInt32.self)
    for t in stride(from: 0, to: original.count, by: 3) {
      let a = Int(indices[t]), b = Int(indices[t+1]), c = Int(indices[t+2])
      let i = slots[a], j = slots[b], k = slots[c]
      if (i | j | k) == 0 { continue }
      let u = position(base, a), v = position(bind, a)
      let old = cross(position(base, b) - u, position(base, c) - u)
      let new = cross(position(bind, b) - v, position(bind, c) - v)
      before[i] += old
      before[j] += old
      before[k] += old
      after[i] += new
      after[j] += new
      after[k] += new
    }
    for i in slots.indices where slots[i] != 0 {
      let slot = slots[i], a = before[slot], b = after[slot]
      guard simd_length_squared(a) > 1e-22, simd_length_squared(b) > 1e-22 else { continue }
      let offset = i * 40 + 12
      let n = base.load(fromByteOffset: offset, as: SIMD3Packed.self).vector
      let updated = n + (simd_normalize(b) - simd_normalize(a))
      if simd_length_squared(updated) > 1e-12 {
        bind.storeBytes(of: SIMD3Packed(simd_normalize(updated)), toByteOffset: offset, as: SIMD3Packed.self)
      }
    }
    return GPUMesh(vertices: buffer, indices: original.indices, count: original.count)
  }
}
